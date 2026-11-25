// SPDX-License-Identifier: Apache-2.0
// Portable prototype. Inputs and control strobes are synchronous to clk.
module pin_engine (
    input wire clk, input wire rst_n, input wire enable,
    input wire load_begin, input wire [6:0] load_length,
    input wire load_write, input wire [5:0] load_address,
    input wire [31:0] load_word, input wire load_commit,
    input wire start, input wire abort_run, input wire [23:0] run_budget,
    input wire [7:0] pins_in,
    input wire [5:0] read_address, input wire read_enable,
    output wire [31:0] read_word,
    output wire [7:0] pins_out, output wire [7:0] pins_oe,
    output reg running, output reg image_valid, output reg loading,
    output reg loader_error, output reg [3:0] reason,
    output reg [23:0] result_data, output reg [1:0] result_count,
    output reg result_error
);
    reg [6:0] length, written, pc;
    reg [7:0] value, direction, od, sampled;
    reg [7:0] scratch0, scratch1;
    reg [7:0] rx_shift;
    reg [3:0] rx_count;
    reg [23:0] remaining, budget;
    wire [31:0] fetch_data, host_data;
    wire [31:0] ins = fetch_data;
    wire [3:0] op = ins[31:28];
    wire [7:0] mask = ins[23:16];
    wire [7:0] selected = ins[8] ? scratch1 : scratch0;
    wire [7:0] shift_mask = 8'b1 << ins[6:4];
    wire shift_bit = ins[9] ? selected[7] : selected[0];
    wire [7:0] shifted = ins[9] ? {selected[6:0],1'b0} : {1'b0,selected[7:1]};
    wire [7:0] decremented = selected - 1'b1;
    wire [23:0] wait_count = op == 4 ? {12'b0,ins[27:16]} : ins[23:0];
    wire match_live = (pins_in & ins[15:8]) == (ins[7:0] & ins[15:8]);
    wire wait_expired = remaining == 1 || (remaining == 0 && wait_count == 1);
    wire [6:0] next_pc =
        op == 5 ? {1'b0,ins[5:0]}
        : op == 7 ? ((sampled & mask) == (ins[15:8] & mask) ? {1'b0,ins[5:0]} : pc + 1'b1)
        : op == 10 ? (decremented != 0 ? {1'b0,ins[5:0]} : pc + 1'b1)
        : op == 3 ? (wait_expired ? pc + 1'b1 : pc)
        : op == 4 ? (match_live ? pc + 1'b1 : pc)
        : (op == 0 || op > 13) ? pc
        : pc + 1'b1;
    assign pins_out = value & ~od;
    assign pins_oe = (rst_n && enable && running) ? direction & (~od | ~value) : 8'b0;
    assign read_word = image_valid && {1'b0,read_address} < length ? host_data : 32'b0;

    // Program store: synchronous dual-port SRAM.
    wire accepted_run = enable && rst_n && !running && !abort_run && !load_begin &&
                        !load_write && !load_commit && start && image_valid &&
                        !loading && run_budget != 0;
    wire exec_fetch = enable && rst_n && running && !abort_run && budget != 0 &&
                      pc < length && next_pc != pc && next_pc < length;
    wire fetch_enable = accepted_run || exec_fetch;
    wire [5:0] fetch_addr = accepted_run ? 6'd0 : next_pc[5:0];
    wire write_ok = enable && rst_n && !running && !abort_run && !load_begin &&
                    load_write && loading && {1'b0,load_address} == written &&
                    written < length && valid_word(load_word,length);
    wire host_enable = read_enable && image_valid && {1'b0,read_address} < length;

    program_store_64x32 u_program_store (
        .clk(clk),
        .write_valid(write_ok), .write_address(load_address), .write_data(load_word),
        .fetch_enable(fetch_enable), .fetch_address(fetch_addr), .fetch_data(fetch_data),
        .host_enable(host_enable), .host_address(read_address), .host_data(host_data)
    );

    function valid_word;
        input [31:0] word;
        input [6:0] image_length;
        begin
            case (word[31:28])
                0,6: valid_word = word[27:0] == 0;
                1: valid_word = word[27:24] == 0;
                2: valid_word = (word[27:0] & 28'hf00ff00) == 0;
                3: valid_word = word[27:24] == 0 && word[23:0] != 0;
                4: valid_word = word[27:16] != 0 && word[15:8] != 0;
                5: valid_word = word[27:6] == 0 && {1'b0,word[5:0]} < image_length;
                7: valid_word = (word[27:0] & 28'hf0000c0) == 0 && {1'b0,word[5:0]} < image_length;
                8: valid_word = word[27:9] == 0;
                9: valid_word = (word[27:0] & 28'hffffc8f) == 0;
                10: valid_word = (word[27:0] & 28'hffffec0) == 0 && {1'b0,word[5:0]} < image_length;
                11: valid_word = (word[27:0] & 28'hfffff8f) == 0;
                12: valid_word = word[27:0] == 0;
                13: valid_word = (word[27:0] & 28'hfffff8f) == 0;
                default: valid_word = 0;
            endcase
        end
    endfunction

    task stop_run;
        input [3:0] why;
        begin
            running <= 0; direction <= 0; remaining <= 0; reason <= why;
            if (why != 2) result_count <= 0;
        end
    endtask

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            running <= 0; image_valid <= 0; loading <= 0; loader_error <= 0;
            reason <= 0; length <= 0; written <= 0; pc <= 0;
            value <= 0; direction <= 0; od <= 0; sampled <= 0;
            remaining <= 0; budget <= 0; scratch0 <= 0; scratch1 <= 0;
            rx_shift <= 0; rx_count <= 0; result_data <= 0;
            result_count <= 0; result_error <= 0;
        end else if (!enable) begin
            stop_run(8);
            if (loading) image_valid <= 0;
            loading <= 0;
        end else if (running) begin
            if (load_begin || load_write || load_commit) loader_error <= 1;
            if (abort_run) stop_run(3);
            else if (budget == 0) stop_run(4);
            else if (pc >= length) stop_run(5);
            else begin
                budget <= budget - 1'b1;
                case (op)
                    0: stop_run(2);
                    1: begin
                        value <= (value & ~mask) | (ins[7:0] & mask);
                        direction <= (direction & ~mask) | (ins[15:8] & mask);
                    end
                    2: begin od <= (od & ~mask) | (ins[7:0] & mask); end
                    3,4: begin
                        if (op == 4 && match_live) begin remaining <= 0; end
                        else if (remaining == 1 || (remaining == 0 && wait_count == 1)) begin
                            remaining <= 0;
                            if (op == 4) stop_run(6);
                        end else remaining <= remaining == 0 ? wait_count - 1'b1 : remaining - 1'b1;
                    end
                    5: begin end
                    6: begin sampled <= pins_in; end
                    7: begin end
                    8: begin
                        if(ins[8]) scratch1 <= ins[7:0]; else scratch0 <= ins[7:0];
                    end
                    9: begin
                        value <= (value & ~shift_mask) | (shift_bit ? shift_mask : 8'b0);
                        direction <= direction | shift_mask;
                        if(ins[8]) scratch1 <= shifted; else scratch0 <= shifted;
                    end
                    10: begin
                        if(ins[8]) scratch1 <= decremented; else scratch0 <= decremented;
                    end
                    11: begin
                        sampled <= pins_in;
                        rx_shift <= {rx_shift[6:0],pins_in[ins[6:4]]};
                        if (rx_count < 8) rx_count <= rx_count + 1'b1;
                        else result_error <= 1;
                    end
                    12: begin
                        if (rx_count == 8 && result_count < 3 && !result_error) begin
                            case (result_count)
                                0: result_data[7:0] <= rx_shift;
                                1: result_data[15:8] <= rx_shift;
                                2: result_data[23:16] <= rx_shift;
                            endcase
                            result_count <= result_count + 1'b1;
                        end else result_error <= 1;
                        rx_shift <= 0;
                        rx_count <= 0;
                    end
                    13: begin
                        sampled <= pins_in;
                        if (rx_count == 0 && result_count < 3 && !result_error) begin
                            case (result_count)
                                0: result_data[7:0] <= {7'b0,pins_in[ins[6:4]]};
                                1: result_data[15:8] <= {7'b0,pins_in[ins[6:4]]};
                                2: result_data[23:16] <= {7'b0,pins_in[ins[6:4]]};
                            endcase
                            result_count <= result_count + 1'b1;
                        end else result_error <= 1;
                    end
                    default: stop_run(5);
                endcase
                pc <= next_pc;
            end
        end else if (abort_run) begin
            stop_run(3);
            if (loading) image_valid <= 0;
            loading <= 0;
        end else if (load_begin) begin
            image_valid <= 0; direction <= 0; written <= 0;
            result_count <= 0; result_error <= 0;
            length <= load_length; reason <= 0;
            loading <= load_length >= 1 && load_length <= 64;
            loader_error <= !(load_length >= 1 && load_length <= 64);
        end else if (load_write) begin
            if (!loading || {1'b0,load_address} != written || written >= length || !valid_word(load_word,length)) begin
                image_valid <= 0; loading <= 0; loader_error <= 1;
            end else begin written <= written + 1'b1; end
        end else if (load_commit) begin
            if (loading && written == length && !loader_error) begin image_valid <= 1; loading <= 0; end
            else begin image_valid <= 0; loading <= 0; loader_error <= 1; end
        end else if (start) begin
            if (image_valid && !loading && run_budget != 0) begin
                running <= 1; pc <= 0; value <= 0; direction <= 0; od <= 0;
                sampled <= 0; remaining <= 0; budget <= run_budget; reason <= 1;
                scratch0 <= 0; scratch1 <= 0; rx_shift <= 0; rx_count <= 0;
                result_data <= 0; result_count <= 0; result_error <= 0;
            end else reason <= 7;
        end
    end
endmodule
