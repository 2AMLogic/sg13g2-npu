// npu_sram_bank -- the PDK seam, IHP SG13G2.
//
// One logical SRAM bank, 1rw1r, synchronous read, byte write mask. This is the
// ONLY PDK-specific module in rtl/; the seven files above this directory are
// byte-identical to the pinned sky130-npu commit (upstream.lock.json).
//
// Two bodies, selected at compile time:
//   * default: the BEHAVIORAL SIMULATION MODEL, unchanged from upstream.
//   * -DNPU_SRAM_MACRO: one IHP dual-port macro per bank,
//     RM_IHPSG13_2P_{1024,512}x32_c2_bm_bist by depth (decision record
//     spec/decisions/0001-sram-bank-macro.md, status: proposed).
//     Port A is the RW port, port B the R port.
// Both keep the port list and timing contract below.
//
// Timing contract (what the rest of rtl/ relies on):
//   * both ports are synchronous; read data is valid in the cycle AFTER the
//     address, and holds until the next enabled read on that port.
//   * RW port: rw_en with rw_we == 0 is a read; rw_we != 0 writes the masked
//     bytes (rw_we[i] enables byte i, byte 0 is bits [7:0]).
//   * R port: read only.
//   * a read and a write to the same word in the same cycle, on different
//     ports, is not used by the NPU and its result is undefined.
`ifdef NPU_SRAM_MACRO
// The macro registers its output at the rising edge of an access with REN high
// and holds it otherwise, so no hold register is needed here. A write keeps
// REN low, so it does not disturb the port's read data.
//
// The PDK's Verilog model must be compiled with -DFUNCTIONAL: without it the
// model routes its inputs through $setuphold delayed nets that a simulator
// without timing checks leaves undriven.
module npu_sram_bank #(
    parameter DEPTH_WORDS = 1024,
    parameter WORD_BITS   = 32
) (
    input  wire                         clk,

    input  wire                         rw_en,
    input  wire [WORD_BITS/8-1:0]       rw_we,
    input  wire [$clog2(DEPTH_WORDS)-1:0] rw_addr,
    input  wire [WORD_BITS-1:0]         rw_wdata,
    output wire [WORD_BITS-1:0]         rw_rdata,

    input  wire                         r_en,
    input  wire [$clog2(DEPTH_WORDS)-1:0] r_addr,
    output wire [WORD_BITS-1:0]         r_rdata
);
    // The macro has a per-bit write mask; expand the byte mask.
    wire [31:0] bit_mask = {{8{rw_we[3]}}, {8{rw_we[2]}},
                            {8{rw_we[1]}}, {8{rw_we[0]}}};
    wire        write    = |rw_we;

    // *_DLY must be tied to 1 (macro datasheet). BIST is disabled.
    generate
        if (WORD_BITS != 32)
            NPU_SRAM_MACRO_needs_32_bit_words u_bad_width ();
        else if (DEPTH_WORDS == 1024) begin : g_macro
            // ARRAY_N = 8, the target: 4 banks of 4 KB.
            RM_IHPSG13_2P_1024x32_c2_bm_bist u_macro (
                .A_CLK(clk), .A_MEN(rw_en), .A_WEN(write), .A_REN(~write),
                .A_ADDR(rw_addr), .A_DIN(rw_wdata), .A_BM(bit_mask),
                .A_DLY(1'b1), .A_DOUT(rw_rdata),
                .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
                .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(10'b0),
                .A_BIST_DIN(32'b0), .A_BIST_BM(32'b0),
                .B_CLK(clk), .B_MEN(r_en), .B_WEN(1'b0), .B_REN(1'b1),
                .B_ADDR(r_addr), .B_DIN(32'b0), .B_BM(32'b0),
                .B_DLY(1'b1), .B_DOUT(r_rdata),
                .B_BIST_CLK(1'b0), .B_BIST_EN(1'b0), .B_BIST_MEN(1'b0),
                .B_BIST_WEN(1'b0), .B_BIST_REN(1'b0), .B_BIST_ADDR(10'b0),
                .B_BIST_DIN(32'b0), .B_BIST_BM(32'b0));
        end else if (DEPTH_WORDS == 512) begin : g_macro
            // ARRAY_N = 4, the fallback: 2 banks of 2 KB.
            RM_IHPSG13_2P_512x32_c2_bm_bist u_macro (
                .A_CLK(clk), .A_MEN(rw_en), .A_WEN(write), .A_REN(~write),
                .A_ADDR(rw_addr), .A_DIN(rw_wdata), .A_BM(bit_mask),
                .A_DLY(1'b1), .A_DOUT(rw_rdata),
                .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
                .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(9'b0),
                .A_BIST_DIN(32'b0), .A_BIST_BM(32'b0),
                .B_CLK(clk), .B_MEN(r_en), .B_WEN(1'b0), .B_REN(1'b1),
                .B_ADDR(r_addr), .B_DIN(32'b0), .B_BM(32'b0),
                .B_DLY(1'b1), .B_DOUT(r_rdata),
                .B_BIST_CLK(1'b0), .B_BIST_EN(1'b0), .B_BIST_MEN(1'b0),
                .B_BIST_WEN(1'b0), .B_BIST_REN(1'b0), .B_BIST_ADDR(9'b0),
                .B_BIST_DIN(32'b0), .B_BIST_BM(32'b0));
        end else
            NPU_SRAM_MACRO_unsupported_depth u_bad_depth ();
    endgenerate
endmodule
`else
module npu_sram_bank #(
    parameter DEPTH_WORDS = 1024,
    parameter WORD_BITS   = 32
) (
    input  wire                         clk,

    // RW port
    input  wire                         rw_en,
    input  wire [WORD_BITS/8-1:0]       rw_we,
    input  wire [$clog2(DEPTH_WORDS)-1:0] rw_addr,
    input  wire [WORD_BITS-1:0]         rw_wdata,
    output reg  [WORD_BITS-1:0]         rw_rdata,

    // R port
    input  wire                         r_en,
    input  wire [$clog2(DEPTH_WORDS)-1:0] r_addr,
    output reg  [WORD_BITS-1:0]         r_rdata
);

    reg [WORD_BITS-1:0] mem [0:DEPTH_WORDS-1];

    integer i;

    always @(posedge clk) begin
        if (rw_en) begin
            if (rw_we == 0) begin
                rw_rdata <= mem[rw_addr];
            end else begin
                for (i = 0; i < WORD_BITS/8; i = i + 1)
                    if (rw_we[i])
                        mem[rw_addr][8*i +: 8] <= rw_wdata[8*i +: 8];
            end
        end
        if (r_en)
            r_rdata <= mem[r_addr];
    end

endmodule
`endif
