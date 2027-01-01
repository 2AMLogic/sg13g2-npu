# flow

Synthesis and place-and-route recipes (Yosys, OpenROAD), driven through klt.

[`pdk/`](pdk/) pins and fetches the SG13G2 views. [`synth/`](synth/) is logic
synthesis and pre-layout STA, run with Yosys and OpenSTA directly.

## Structural power delivery (T1 item 11)

**Every `klt place-and-route` request in this directory carries a `power`
block, and every digital claim built on one is gated on three reads, not
one.** Without `request.power`, `klt place-and-route` still reaches
`target_stage: "route"` and reports `status: "ok"` having run no `tapcell`,
no `global_connect`, no `pdngen` and no filler placement — the routed DEF
has no `SPECIALNETS` section at all, and gate-level LVS still reports
`match`, because a signal-only compare has nothing to say about power. That
is the exact shape `sky130-fpga#41` and `sky130-usb2-phy#59` shipped with.

**`power.row_rail.emitted: true` in a response is not evidence of a PDN
either.** It is a `sky130_fd_sc_hd`-only routing-obstruction fallback
(klayout-tools issue #1442): a real, drawn row-rail shape that keeps the
router from treating a standard cell's own `VPWR`/`VGND` rail as open space
even when `request.power` was omitted entirely. It draws no strap grid, runs
no `tapcell`, and inserts no filler — `emitted: true` only means the
fallback fired, never that a PDN exists.

The three gates, and where each is read:

1. **`power.pdn: true`** in the P&R response, with
   `request.power.require_connected_supplies: true` and zero crossed or
   unconnected supply pins. SG13G2 has no tapcell or endcap master. Check
   the built-in well and substrate contacts at ERC.
2. **`power_connectivity.status: "match"`** in a `klt lvs` response — which
   requires `reference.form: "gate-level-verilog"`, the only reference form
   for which `klt lvs` runs the power/ground half of the compare at all.
   Gate on **both** `status` and `power_connectivity.status`; the exit code
   reflects the signal verdict only.
3. **A `klt erc` supply read** declaring `power_net`/`ground_net` as
   `"kind": "supply"` over every strap layer, reporting one electrical
   island per supply and zero `missing_tie`.

The [four-SRAM floorplan](par/README.md) uses Metal1 row rails, Metal4 and
Metal5 distribution straps and both TopMetal layers. Cut the rows around
each SRAM before creating the rails. Check every Metal4 port figure on
`VDD!`, `VDDARRAY!` and `VSS!` against the connected grid.
