"""Build the submission: submission/<TEAM>/<TEAM>.ipynb (outputs cleared) and <TEAM>.py from solution/solution.py.

  .venv/bin/python tools/export_notebook.py --team Group_07

Cell layout follows the Quick start doc: 0 team name, 1 gdown (unused), 2 pip, 3 imports, 4 class Solution,
5 download public test, 6 scoring. Cells 5 and 6 are copied unchanged from GettingStarted_v2.ipynb.
"""
import argparse, copy, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def split_solution(src):
    """Imports (everything before `class Solution`) go to cell 3, the class to cell 4."""
    lines_ = src.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines_) if line.startswith('class Solution')]
    if len(starts) != 1:
        raise SystemExit('solution.py: expected exactly one top-level `class Solution`')
    imports = ''.join(lines_[:starts[0]]).strip('\n')
    body = ''.join(lines_[starts[0]:]).strip('\n')
    for line in body.splitlines()[1:]:
        if line.strip() and not line[0].isspace():
            raise SystemExit(f'solution.py: top-level code after class Solution: {line!r}')
    for line in imports.splitlines():
        if line.strip() and not line.startswith(('import ', 'from ', 'try:', 'except', '    ', '#')):
            raise SystemExit(f'solution.py: only imports may precede class Solution: {line!r}')
    return imports, body


def lines(text):
    ls = text.split('\n')
    return [l + '\n' for l in ls[:-1]] + [ls[-1]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--team', default='Group_xx')
    ap.add_argument('--template', default=os.path.join(ROOT, 'GettingStarted_v2.ipynb'))
    a = ap.parse_args()
    with open(os.path.join(ROOT, 'solution', 'solution.py'), encoding='utf-8') as f:
        imports, body = split_solution(f.read())
    with open(a.template, encoding='utf-8') as f:
        nb = json.load(f)
    if len(nb['cells']) != 7:
        raise SystemExit(f'template has {len(nb["cells"])} cells, expected 7')
    cells = copy.deepcopy(nb['cells'])
    cells[0]['source'] = lines(f"# Change your team name to Group_xx\nTEAM_NAME = '{a.team}'")
    cells[1]['source'] = lines('# NOTE: you CAN change this cell\n# If you want to use your own database, download it here\n'
                               '# (not used: the solution needs only the three lists given to Solution)')
    cells[2]['source'] = lines('# NOTE: you CAN change this cell\n# Add more to your needs\n# you must place ALL pip install here\n'
                               '!pip install editdistance')
    cells[3]['source'] = lines('# NOTE: you CAN change this cell\n# import your library here\n' + imports)
    cells[4]['source'] = lines('# NOTE: you MUST change this cell\n# New methods / functions must be written under class Solution.\n' + body)
    for c in cells:
        if c['cell_type'] == 'code':
            c['outputs'] = []
            c['execution_count'] = None
    nb['cells'] = cells
    out_dir = os.path.join(ROOT, 'submission', a.team)
    os.makedirs(out_dir, exist_ok=True)
    ipynb = os.path.join(out_dir, f'{a.team}.ipynb')
    with open(ipynb, 'w', encoding='utf-8') as f:
        json.dump(nb, f, ensure_ascii=False, indent=2)
        f.write('\n')
    jupyter = os.path.join(os.path.dirname(sys.executable), 'jupyter')
    subprocess.run([jupyter, 'nbconvert', '--to', 'python', ipynb, '--output', a.team, '--output-dir', out_dir],
                   check=True, capture_output=True)
    print('wrote', ipynb, 'and', os.path.join(out_dir, f'{a.team}.py'))


if __name__ == '__main__':
    main()
