// program_store_64x32
//
// Program store made from one IHP RM_IHPSG13_2P_64x32_c2 dual-port SRAM.
//
// Port A handles CPU writes (write_valid) and instruction fetches
// (fetch_enable). Port B handles host reads (host_enable). A write suppresses
// both the fetch and host read strobes on that clock edge. Both clocks are
// driven from clk; both DLY pins are tied high per the macro contract.
// The macro's registered outputs are exposed directly, so a disabled port
// holds its last latched value.
//
// Legal writes happen only when both reads are idle; reads sample their
// address on a rising edge. Unwritten locations are unspecified and there is
// no memory reset.

`timescale 1ns/1ps
module program_store_64x32 (
    input  wire        clk,
    input  wire        write_valid,
    input  wire [5:0]  write_address,
    input  wire [31:0] write_data,
    input  wire        fetch_enable,
    input  wire [5:0]  fetch_address,
    output wire [31:0] fetch_data,
    input  wire        host_enable,
    input  wire [5:0]  host_address,
    output wire [31:0] host_data
);

    // Writes to port A and suppress both read strobes for that edge.
    wire read_gate = ~write_valid;

    // Port A: writes and instruction fetches.
    wire a_men = write_valid | fetch_enable;
    wire a_wen = write_valid;
    wire a_ren = fetch_enable & read_gate;

    // Port B: host reads only; WEN and DIN tied to zero.
    wire b_men = host_enable & read_gate;
    wire b_ren = host_enable & read_gate;

    RM_IHPSG13_2P_64x32_c2 u_sram (
        .A_CLK(clk), .A_MEN(a_men), .A_WEN(a_wen), .A_REN(a_ren),
        .A_ADDR(write_valid ? write_address : fetch_address),
        .A_DIN(write_data), .A_DLY(1'b1), .A_DOUT(fetch_data),
        .B_CLK(clk), .B_MEN(b_men), .B_WEN(1'b0), .B_REN(b_ren),
        .B_ADDR(host_address), .B_DIN(32'b0), .B_DLY(1'b1), .B_DOUT(host_data)
    );

endmodule
