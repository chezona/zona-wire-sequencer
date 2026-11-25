// SPDX-License-Identifier: Apache-2.0
// Sampled mode-0 host transport. All inputs here are synchronized to clk.
module serial_loader (
 input wire clk, rst_n, enable, input wire sclk, mosi, cs_n,
 input wire execution_fault, running, loading, image_valid, loader_error, input wire [3:0] reason,
 input wire [31:0] read_word, input wire [23:0] result_data,
 input wire [1:0] result_count, input wire result_error,
 output wire link_idle, output reg miso, output reg transport_error,
 output reg load_begin, load_write, load_commit,
 output reg [6:0] load_length, output reg [5:0] load_address, read_address,
 output reg read_enable,
 output reg [31:0] load_word, output reg [23:0] run_budget
);
 reg old_clk, old_cs, armed, active, overflow, crc_good;
 assign link_idle = cs_n && old_cs && !active && !load_begin && !load_write && !load_commit;
 reg [2:0] bit_count;
 reg [3:0] byte_count;
 reg [7:0] rx, command, crc, address;
 reg [31:0] payload, tx;
 wire [7:0] received = {rx[6:0],mosi};
 wire [3:0] crc_index = command == 2 ? 6 : command == 6 ? 4 : (command == 1 || command == 4 || command == 7) ? 2 : 1;
 wire [3:0] frame_length = command == 2 ? 7 : command == 6 ? 5 : command == 1 ? 3 : command == 4 ? 7 : command == 7 ? 5 : command == 5 ? 4 : 2;
 wire known = command >= 1 && command <= 7;
 wire result_ready = address < 3 && address < {6'b0,result_count} && !result_error &&
                     !running && reason == 2 && !loading && !loader_error &&
                     !transport_error && !execution_fault;
 wire [7:0] selected_result = address == 0 ? result_data[7:0] :
                              address == 1 ? result_data[15:8] : result_data[23:16];
 wire [7:0] status = {command == 7 && result_ready,1'b0,loading,image_valid,
                      (loader_error || transport_error || execution_fault || result_error),
                      reason==2,running,1'b0};
 function [7:0] crc8;
  input [7:0] previous, data;
  reg [7:0] c; integer i;
  begin c=previous^data; for(i=0;i<8;i=i+1) c=c[7] ? (c<<1)^8'h07 : c<<1; crc8=c; end
 endfunction
 always @(posedge clk or negedge rst_n) begin
  if (!rst_n) begin
   old_clk<=0;old_cs<=1;armed<=0;active<=0;overflow<=0;crc_good<=0;
   bit_count<=0;byte_count<=0;rx<=0;command<=0;crc<=0;address<=0;payload<=0;tx<=0;
   miso<=0;transport_error<=0;load_begin<=0;load_write<=0;load_commit<=0;
   load_length<=0;load_address<=0;load_word<=0;read_address<=0;read_enable<=0;run_budget<=0;
  end else begin
   old_clk<=sclk;old_cs<=cs_n;
   load_begin<=0;load_write<=0;load_commit<=0;read_enable<=0;
   if (!enable) begin armed<=0;active<=0;miso<=0; end
   else begin
    if(cs_n) begin
     armed<=1;miso<=0;
     if(!old_cs && active) begin
      active<=0;
      if(!known || overflow || bit_count!=0 || byte_count!=frame_length || !crc_good ||
         ((command==2 || command==4) && address>=64) ||
         (command==1 && (address==0 || address>64)) ||
         (command==6 && (payload[23:0]==0 || running))) begin
       transport_error<=1;
       // Cancel a partial image without aborting a running engine.
       if(loading && !running) begin load_begin<=1;load_length<=0; end
      end else case(command)
       1: begin load_begin<=1;load_length<=address[6:0];transport_error<=0; end
       2: begin load_write<=1;load_address<=address[5:0];load_word<=payload; end
       3: load_commit<=1;
       6: run_budget<=payload[23:0];
       default: begin end
      endcase
     end
    end else if(old_cs && armed) begin
     active<=1;armed<=0;overflow<=0;crc_good<=0;
     bit_count<=0;byte_count<=0;rx<=0;crc<=0;command<=0;payload<=0;tx<=0;miso<=0;
    end else if(active) begin
     if(!old_clk && sclk) begin
      rx<=received;
      bit_count<=bit_count+1'b1;
      if(bit_count==7) begin
       if(byte_count==15) overflow<=1; else byte_count<=byte_count+1'b1;
       if(byte_count==0) begin command<=received;crc<=crc8(0,received); end
       else if(byte_count<crc_index) begin
        crc<=crc8(crc,received);
        if(byte_count==1 && (command==1 || command==2 || command==4 || command==7)) begin address<=received;read_address<=received[5:0]; if(command==4) read_enable<=received<64; end
        if(command==2) case(byte_count)
         2:payload[7:0]<=received;3:payload[15:8]<=received;4:payload[23:16]<=received;5:payload[31:24]<=received;
        endcase
        if(command==6) case(byte_count)
         1:payload[7:0]<=received;2:payload[15:8]<=received;3:payload[23:16]<=received;
        endcase
       end else if(byte_count==crc_index) begin
        crc_good<=received==crc;
        if(received==crc) begin
         if(command==4 && address<64 && image_valid) tx<=read_word;
         else if(command==5) tx<={status,4'b0,reason,16'b0};
         else if(command==7) tx<={status,result_ready ? selected_result : 8'b0,16'b0};
        end
       end
      end
     end
     if(old_clk && !sclk) begin miso<=tx[31];tx<={tx[30:0],1'b0}; end
    end
   end
  end
 end
endmodule
