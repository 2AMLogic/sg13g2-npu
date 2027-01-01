"""Create the row-only DEF consumed by place-and-route.json.

Cut standard-cell rows at the SRAM keepouts before PDN generation. Otherwise
the Metal1 followpins cross the SRAM interiors even when global_connect passes.
"""
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / 'build'
CELLS = BUILD / 'pdk/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef'


def main():
    request = json.loads((HERE / 'place-and-route.json').read_text())
    scratch = BUILD / 'floorplan'
    scratch.mkdir(exist_ok=True, parents=True)
    macros = request['macros']
    keepouts = {macro['keepout'] for macro in macros}
    if len(keepouts) != 1:
        raise ValueError('cut_rows requires a common macro keepout')
    halo = keepouts.pop()
    commands = [f'read_lef {{{CELLS / name}}}' for name in ('sg13g2_tech.lef', 'sg13g2_stdcell.lef')]
    commands.extend(f'read_lef {{{(HERE / name).resolve()}}}' for name in sorted({m['lef'] for m in macros}))
    commands.extend([
        f'read_verilog {{{(HERE / request["netlist"]).resolve()}}}',
        f'link_design {request["hdl_toplevel"]}',
        'initialize_floorplan -die_area {0 0 1800 1700} -core_area {10.08 11.34 1789.92 1689.66} -site CoreSite',
    ])
    for macro in macros:
        commands.append(f'place_macro -macro_name {{{macro["instance"]}}} '
                        f'-location {{{macro["x_um"]} {macro["y_um"]}}} '
                        f'-orientation {macro["orientation"]} -exact')
    commands.extend([f'cut_rows -halo_width_x {halo} -halo_width_y {halo}', 'write_def placed.def'])
    script = scratch / 'floorplan.tcl'
    script.write_text('\n'.join(commands) + '\n')
    subprocess.run(['openroad', '-no_init', '-exit', str(script)], cwd=scratch, check=True)
    # The next link_design owns all components, ports and nets; import only
    # the boundary and clipped site rows. KLT creates the routing tracks.
    fields = {'VERSION', 'DIVIDERCHAR', 'BUSBITCHARS', 'DESIGN', 'UNITS', 'DIEAREA', 'ROW'}
    with (scratch / 'placed.def').open() as placed, (HERE / request['floorplan']['def_path']).open('w') as rows:
        for line in placed:
            if line.partition(' ')[0] in fields:
                rows.write(line)
        rows.write('END DESIGN\n')


if __name__ == '__main__':
    main()
