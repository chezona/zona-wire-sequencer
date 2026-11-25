// SPDX-License-Identifier: Apache-2.0
// Candidate Tiny Tapeout wrapper; not yet selected in submission info.yaml.
module tt_um_protocol_engine (
 input wire [7:0] ui_in, output wire [7:0] uo_out,
 input wire [7:0] uio_in, output wire [7:0] uio_out, uio_oe,
 input wire ena, clk, rst_n
);
 reg [1:0] reset_pipe;
 reg [7:0] host_meta,host_sync,pins_meta,pins_sync;
 reg run_old;
 wire reset_ok=reset_pipe[1];
 always @(posedge clk or negedge rst_n) begin
  if(!rst_n) begin reset_pipe<=0;host_meta<=8'h04;host_sync<=8'h04;pins_meta<=0;pins_sync<=0;run_old<=0;end
  else begin
   reset_pipe<={reset_pipe[0],1'b1};host_meta<=ui_in;host_sync<=host_meta;
   pins_meta<=uio_in;pins_sync<=pins_meta;run_old<=host_sync[3];
  end
 end
 wire link_idle;
 wire begin_load,write_load,commit_load,running,valid,loading,loader_error,transport_error,miso;
 wire [6:0] length;
 wire [5:0] address,read_address;
 wire read_enable;
 wire [31:0] word_in,word_out;
 wire [23:0] budget;
 wire [3:0] reason;
 wire [23:0] result_data;
 wire [1:0] result_count;
 wire result_error;
 wire [7:0] core_oe;
 reg sticky_execution_fault;
 wire execution_fault = sticky_execution_fault || reason==4 || reason==5 || reason==6 || reason==7;
 always @(posedge clk or negedge reset_ok) begin
  if(!reset_ok) sticky_execution_fault<=0;
  else if(begin_load && !running && length>=1 && length<=64) sticky_execution_fault<=0;
  else if(reason==4 || reason==5 || reason==6 || reason==7) sticky_execution_fault<=1;
 end
 wire start = host_sync[3] && !run_old && link_idle && !loading && !transport_error && !loader_error && !execution_fault;
 serial_loader loader(.clk(clk),.rst_n(reset_ok),.enable(ena),.sclk(host_sync[0]),.mosi(host_sync[1]),.cs_n(host_sync[2]),
  .execution_fault(execution_fault),.running(running),.loading(loading),.image_valid(valid),.loader_error(loader_error),.reason(reason),.read_word(word_out),
  .result_data(result_data),.result_count(result_count),.result_error(result_error),
  .link_idle(link_idle),.miso(miso),.transport_error(transport_error),.load_begin(begin_load),.load_write(write_load),.load_commit(commit_load),
  .load_length(length),.load_address(address),.read_address(read_address),.read_enable(read_enable),.load_word(word_in),.run_budget(budget));
 pin_engine engine(.clk(clk),.rst_n(reset_ok),.enable(ena),.load_begin(begin_load),.load_length(length),
  .load_write(write_load),.load_address(address),.load_word(word_in),.load_commit(commit_load),
  .start(start),.abort_run(host_sync[4]),.run_budget(budget),.pins_in(pins_sync),
  .read_address(read_address),.read_enable(read_enable),.read_word(word_out),.pins_out(uio_out),.pins_oe(core_oe),
  .running(running),.image_valid(valid),.loading(loading),.loader_error(loader_error),.reason(reason),
  .result_data(result_data),.result_count(result_count),.result_error(result_error));
 assign uio_oe = (ena && rst_n) ? core_oe : 8'b0;
 wire fault=transport_error || loader_error || execution_fault;
 assign uo_out={2'b0,loading,valid,fault,reason==2,running,miso};
endmodule
