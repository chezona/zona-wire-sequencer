import json
import os
from pathlib import Path
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer
from tools.host_protocol import crc8,frame
from tools.engine_contract import encode,uart_program,Instruction as I,Row
from test_engine_contract import check_uart

EVIDENCE_DIR=Path(os.environ.get('PROTOCOL_EVIDENCE_DIR',str(Path(__file__).resolve().parents[1]/'research/serial-engine')))

def save_trace(kind, evidence):
    path=EVIDENCE_DIR/'protocol-traces.json'
    records=json.loads(path.read_text()) if path.exists() else []
    records.append({'kind':kind,**evidence})
    path.write_text(json.dumps(records,indent=2)+'\n')

class Host:
    def __init__(self,dut,half=80,phase=3):
        self.dut,self.half,self.phase=dut,half,phase
        self.ui=4
    def pin(self,bit,value):
        self.ui=(self.ui&~(1<<bit))|(int(value)<<bit)
        self.dut.ui_in.value=self.ui
    async def delay(self,n=None):await Timer(self.half if n is None else n,unit='ns')
    async def transfer(self,data,*,bits=None):
        await self.delay(self.phase+1)
        self.pin(0,0);self.pin(2,0);await self.delay()
        response=[];received=0
        for index in range(len(data)*8 if bits is None else bits):
            self.pin(1,(data[index//8]>>(7-index%8))&1)
            await self.delay();self.pin(0,1)
            await self.delay();received=(received<<1)|(int(self.dut.uo_out.value)&1)
            self.pin(0,0)
            if index%8==7:response.append(received&255)
        await self.delay();self.pin(2,1);await self.delay(160)
        return bytes(response)
    async def command(self,cmd,payload=b''):
        return await self.transfer(frame(cmd,payload))
    async def load(self,program):
        await self.command(1,bytes([len(program)]))
        for address,ins in enumerate(program):
            await self.command(2,bytes([address])+encode(ins).to_bytes(4,'little'))
        await self.command(3)
        assert int(self.dut.uo_out.value)&16,'not committed'
        assert not int(self.dut.uo_out.value)&8,'loader fault'
        for address,ins in enumerate(program):
            data=await self.command(4,bytes([address]))
            assert int.from_bytes(data[-4:],'big')==encode(ins),f'readback address {address}'
    async def run_uart(self,payload,period):
        await self.load(uart_program(payload,period))
        await self.command(6,(1024).to_bytes(3,'little'))
        self.pin(3,1)
        for _ in range(12):
            await RisingEdge(self.dut.clk);await Timer(1,unit='ns')
            if int(self.dut.uo_out.value)&2:break
        else:raise AssertionError('no start')
        rows=[]
        for cycle in range(1025):
            await RisingEdge(self.dut.clk);await Timer(1,unit='ns')
            status=int(self.dut.uo_out.value)
            rows.append(Row(cycle,0,int(self.dut.uio_out.value),int(self.dut.uio_oe.value),'RUNNING' if status&2 else 'HALT' if status&4 else 'FAULT'))
            if not status&2:break
        check_uart(rows,payload,period)
        save_trace('UART',{'payload':payload,'bit_cycles':period,'phase_ns':self.phase,'rows':[r.__dict__ for r in rows]})
        self.pin(3,0);await self.delay(160)

@cocotb.test()
async def serial_images_and_negative_frames(dut):
    capture=EVIDENCE_DIR/'protocol-traces.json'
    capture.unlink(missing_ok=True)
    dut.clk.value=0;dut.rst_n.value=0;dut.ena.value=1;dut.ui_in.value=4;dut.uio_in.value=0
    cocotb.start_soon(Clock(dut.clk,20,unit='ns').start())
    await Timer(80,unit='ns');dut.rst_n.value=1;await Timer(160,unit='ns')
    assert crc8(b'123456789')==0xf4
    host=Host(dut)
    # Full required payload/timing replacement through external host pins.
    await host.run_uart([0x55,0xa3],16)
    host.phase=11
    await host.run_uart([0,255],23)
    # Sweep minimum half-period and phases using a small load/readback/execute.
    for phase in [0,3,7,11,19]:
        host.phase=phase
        await host.run_uart([0x55],2)
    # Bad CRC, truncated bits, extra bytes, invalid address/word/target and missing words.
    halt=[I('HALT')]
    for label in ['crc','partial','extra','address','reserved','target','missing','unknown']:
        await host.command(1,b'\x01')
        if label=='crc':
            bad=bytearray(frame(2,b'\x00'+bytes(4)));bad[-1]^=1;await host.transfer(bad)
        elif label=='partial':await host.transfer(frame(2,b'\x00'+bytes(4)),bits=37)
        elif label=='extra':await host.transfer(frame(2,b'\x00'+bytes(4))+b'\x00')
        elif label=='address':await host.command(2,b'\x40'+bytes(4))
        elif label=='reserved':await host.command(2,b'\x00'+(1).to_bytes(4,'little'))
        elif label=='target':await host.command(2,b'\x00'+encode(I('JMP',target=1)).to_bytes(4,'little'))
        elif label=='missing':await host.command(3)
        else:await host.transfer(bytes([0x99,crc8(bytes([0x99]))]))
        assert not int(dut.uo_out.value)&16,label+' valid'
        assert int(dut.uo_out.value)&8,label+' no error'
        host.pin(3,1);await host.delay(160)
        assert not int(dut.uo_out.value)&2,label+' started'
        host.pin(3,0);await host.delay(160)
        await host.load(halt) # Explicit recovery by a fresh BEGIN.
    # A selected host link must suppress a run edge; it must not queue it.
    host.pin(2,0);await host.delay(160);host.pin(3,1);await host.delay(160)
    assert not int(dut.uo_out.value)&2,'run accepted during CS'
    host.pin(2,1);await host.delay(160)
    assert not int(dut.uo_out.value)&2,'run was deferred'
    host.pin(3,0);await host.delay(160)
    await host.load(halt) # Empty selected frame deliberately sets transport error.
    # Read the externally returned status and reason.
    status=await host.command(5)
    assert status[-2]&16 and not status[-2]&8
    # Abort a long-running program; release without requiring the serial host.
    await host.load([I('DRIVE',mask=1,direction=1,value=1),I('JMP',target=1)])
    await host.command(6,(500000).to_bytes(3,'little'))
    host.pin(3,1);await host.delay(200);host.pin(3,0)
    assert int(dut.uio_oe.value)==1
    host.pin(4,1);await host.delay(160)
    assert not int(dut.uo_out.value)&2 and int(dut.uio_oe.value)==0
    host.pin(4,0);await host.delay(160)
    # Disable during a selected partial frame, then re-enable with CS still low.
    await host.command(1,b'\x01')
    host.pin(2,0);await host.delay(160);dut.ena.value=0;await host.delay(80)
    assert not int(dut.uo_out.value)&16 and int(dut.uio_oe.value)==0
    dut.ena.value=1;await host.delay(160)
    assert not int(dut.uo_out.value)&16
    host.pin(2,1);await host.delay(160);await host.load(halt)
    dut._log.info('PASS: seven serial-loaded UART images, five phase offsets, eight malformed-frame classes, status, abort and disable recovery')

async def start_collect(host,peer=None,budget=2048):
    dut=host.dut
    await host.command(6,budget.to_bytes(3,'little'))
    host.pin(3,1)
    for _ in range(12):
        await RisingEdge(dut.clk);await Timer(1,unit='ns')
        if int(dut.uo_out.value)&2:break
    else:raise AssertionError('no start')
    rows=[]
    for cycle in range(budget+1):
        await RisingEdge(dut.clk);await Timer(1,unit='ns')
        status=int(dut.uo_out.value)
        rows.append((cycle,int(dut.uio_out.value),int(dut.uio_oe.value),status))
        if not status&2:break
    host.pin(3,0);await host.delay(160)
    assert not rows[-1][2],'terminal OE release'
    return rows

@cocotb.test()
async def serial_spi_i2c_programs(dut):
    from tools.protocol_programs import spi_program,i2c_program
    dut.clk.value=0;dut.rst_n.value=0;dut.ena.value=1;dut.ui_in.value=4;dut.uio_in.value=0
    cocotb.start_soon(Clock(dut.clk,20,unit='ns').start())
    await Timer(80,unit='ns');dut.rst_n.value=1;await Timer(160,unit='ns')
    host=Host(dut,phase=7)
    for miso in [0,4]:
        dut.uio_in.value=miso
        await host.load(spi_program(0xa5,half=4))
        rows=await start_collect(host)
        edges=[];previous=0
        for cycle,data,oe,status in rows:
            if status&2:
                assert oe&15==11,'SPI direction'
                if data&1 and not previous&1:
                    assert not data&8,'CS inactive at SPI edge'
                    edges.append((cycle,(data>>1)&1))
            previous=data
        assert len(edges)==8,'SPI edge completeness'
        assert [bit for _,bit in edges]==[(0xa5>>bit)&1 for bit in range(7,-1,-1)],'SPI bit order'
        assert [b[0]-a[0] for a,b in zip(edges,edges[1:])]==[8]*7,'SPI clock period'
        assert any(data&128 and oe&128 for _,data,oe,_ in rows)==bool(miso),'SPI sampled response branch'
        assert rows[-1][3]&4 and not rows[-1][3]&8
        save_trace('SPI',{'payload':0xa5,'miso_level':int(bool(miso)),'rows':rows,'edges':edges})
    # A clocked digital peer resolves pull-ups and open-drain outputs independently.
    async def i2c_peer(ack,stretch,record,stuck=False):
        old_scl=old_sda=1;old_oe=0;rises=0;active=False;peer_sda=0;hold=0
        while True:
            await RisingEdge(dut.clk);await Timer(2,unit='ns')
            data,oe=int(dut.uio_out.value),int(dut.uio_oe.value)
            assert not data&oe&3,'I2C drove high'
            running=bool(int(dut.uo_out.value)&2)
            if active and old_oe&1 and not oe&1 and stretch:
                hold=stretch;record.append(('STRETCH',stretch))
            peer_scl=stuck or hold>0
            if hold:hold-=1
            scl=0 if oe&1 or peer_scl else 1
            sda=0 if oe&2 or peer_sda else 1
            if running and not active and old_sda and not sda and scl:
                active=True;record.append(('START',))
            if active:
                if not old_scl and scl:
                    rises+=1;record.append(('RISE',rises,sda))
                if old_scl and not scl:
                    if rises==8 and ack:peer_sda=1
                    if rises==9:peer_sda=0
                if not old_sda and sda and scl:
                    record.append(('STOP',));active=False
            resolved=(data&oe)|(3&~oe&~(int(peer_scl)|(peer_sda<<1)))
            dut.uio_in.value=resolved&255
            old_scl,old_sda,old_oe=scl,sda,oe
    for ack,stretch in [(True,0),(False,0),(True,6)]:
        record=[]
        peer=cocotb.start_soon(i2c_peer(ack,stretch,record))
        await host.load(i2c_program(0xa5))
        rows=await start_collect(host)
        peer.cancel()
        edges=[event for event in record if event[0]=='RISE']
        # STOP preparation raises SCL once after the nine transfer/ACK clocks.
        assert len(edges)==10,(ack,stretch,record)
        assert [event[2] for event in edges[:8]]==[(0xa5>>bit)&1 for bit in range(7,-1,-1)],record
        assert edges[8][2]==int(not ack),'ACK/NACK level'
        boundaries=[event for event in record if event[0] in {'START','STOP'}]
        assert boundaries==[('START',),('STOP',)],record
        if stretch:assert len([e for e in record if e[0]=='STRETCH'])==10,'stretch completeness'
        assert any(data&128 and oe&128 for _,data,oe,_ in rows)==ack,'sampled ACK branch'
        assert rows[-1][3]&4 and not rows[-1][3]&8,'I2C completion'
        save_trace('I2C',{'payload':0xa5,'ack':ack,'stretch_cycles':stretch,'rows':rows,'peer_events':record})
    record=[];peer=cocotb.start_soon(i2c_peer(False,0,record,stuck=True))
    await host.load(i2c_program(0xa5));rows=await start_collect(host)
    peer.cancel()
    assert rows[-1][3]&8 and not rows[-1][3]&4,'stuck bus must fault'
    response=await host.command(5)
    assert response[-1]==6,'stuck bus timeout reason'
    save_trace('I2C-stuck',{'rows':rows,'reason':response[-1]})
    host.pin(3,1);await host.delay(160)
    assert not int(dut.uo_out.value)&2,'faulted run restarted'
    host.pin(3,0);await host.delay(160)
    await host.load([I('HALT')])
    assert not int(dut.uo_out.value)&8,'fault recovery BEGIN'
    dut._log.info('PASS: two SPI response branches; I2C ACK, NACK, six-cycle stretch and stuck-bus timeout through serial-loaded programs')

@cocotb.test()
async def compact_multibyte_i2c(dut):
    from tools.protocol_programs import i2c_write_program
    dut.clk.value=0;dut.rst_n.value=0;dut.ena.value=1;dut.ui_in.value=4;dut.uio_in.value=3
    cocotb.start_soon(Clock(dut.clk,20,unit='ns').start())
    await Timer(80,unit='ns');dut.rst_n.value=1;await Timer(160,unit='ns')
    host=Host(dut,phase=11)
    async def peer_model(acks,stretch,record,bus_rows,stuck_at=None):
        old_scl=old_sda=1;old_oe=0;active=False;rises=0;peer_sda=0;hold=0;cycle=0
        while True:
            await RisingEdge(dut.clk);await Timer(2,unit='ns')
            data,oe=int(dut.uio_out.value),int(dut.uio_oe.value)
            assert not data&oe&3,'open-drain high drive'
            running=bool(int(dut.uo_out.value)&2)
            if active and old_oe&1 and not oe&1 and stretch:
                hold=stretch;record.append(('STRETCH',cycle,stretch))
            peer_scl=hold>0 or (stuck_at is not None and active and rises>=stuck_at)
            if hold:hold-=1
            scl=0 if oe&1 or peer_scl else 1
            sda=0 if oe&2 or peer_sda else 1
            if running and not active and old_sda and not sda and scl:
                active=True;record.append(('START',cycle))
            if active:
                if not old_scl and scl:
                    rises+=1;record.append(('RISE',cycle,rises,sda))
                if old_scl and not scl:
                    if rises%9==8:
                        peer_sda=int(acks[rises//9])
                    elif rises%9==0:peer_sda=0
                if not old_sda and sda and scl:
                    record.append(('STOP',cycle));active=False
            resolved=(data&oe)|(3&~oe&~(int(peer_scl)|(peer_sda<<1)))
            dut.uio_in.value=resolved&255
            if running:bus_rows.append((cycle,scl,sda,oe,data,int(peer_scl),peer_sda))
            old_scl,old_sda,old_oe=scl,sda,oe;cycle+=1
    # Non-palindromic bytes distinguish MSB-first from LSB-first shifting.
    payload=[0xa4,0x12,0x37]
    settings=[([True,True,True],0,6,None),([True,True,True],6,6,None),
              ([False,True,True],0,6,None),([True,False,True],0,6,None),
              ([True,True,False],0,6,None),([True,True,True],0,250,None),
              ([True,True,True],0,6,12)]
    for acks,stretch,half,stuck_at in settings:
        record=[];bus_rows=[]
        peer=cocotb.start_soon(peer_model(acks,stretch,record,bus_rows,stuck_at))
        program=i2c_write_program(0x52,[0x12,0x37],half=half)
        assert len(program)<=64
        await host.load(program)
        rows=await start_collect(host,budget=20000 if half==250 else 2048)
        peer.cancel()
        edges=[e for e in record if e[0]=='RISE']
        if stuck_at is not None:
            assert len(edges)==stuck_at,'stuck-clock position'
            assert rows[-1][3]&8 and not rows[-1][3]&4,'stuck clock did not fault'
            response=await host.command(5);assert response[-1]==6,'expected timeout'
            assert not any(e[0]=='STOP' for e in record),'false STOP claim on stuck clock'
        else:
            count=next((i+1 for i,ack in enumerate(acks) if not ack),len(acks))
            assert len(edges)==count*9+1,'missing or extra clock'
            for byte in range(count):
                assert [e[3] for e in edges[byte*9:byte*9+8]]==[(payload[byte]>>bit)&1 for bit in range(7,-1,-1)],record
                assert edges[byte*9+8][3]==int(not acks[byte]),'ACK slot'
            assert [e[0] for e in record if e[0] in {'START','STOP'}]==['START','STOP'],record
            assert any(data&128 and oe&128 for _,data,oe,_ in rows)==all(acks),'all-ACK marker'
            assert rows[-1][3]&4 and not rows[-1][3]&8,'normal completion'
            if stretch:assert len([e for e in record if e[0]=='STRETCH'])==count*9+1,'stretch count'
            # Check resolved high/low durations independently of decoded instructions.
            old=1;transition_cycle=None
            for cycle,scl,sda,oe,data,peer_scl,peer_sda in bus_rows:
                if scl!=old:
                    if transition_cycle is not None:
                        assert cycle-transition_cycle>=half,'short resolved SCL phase'
                    transition_cycle=cycle;old=scl
        save_trace('I2C-compact',{'bytes':payload,'acks':acks,'stretch_cycles':stretch,'half_cycles':half,
                                  'stuck_at_rise':stuck_at,'words':len(program),'rows':rows,'peer_events':record,'resolved_bus':bus_rows})
    dut._log.info('PASS: compact address+two-data-byte I2C; ACK, NACK at each byte, stretch, 250-cycle half-period and mid-transfer stuck clock')
