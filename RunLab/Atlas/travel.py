"""Read local fast travel lookup data and cross-check endpoints against the atlas."""
import csv, json, re, subprocess, sys
from pathlib import Path
import os

BASE=Path(__file__).resolve().parent
GAME=Path(os.environ.get('SILKSONG_GAME_ROOT') or BASE/'game')
DLL=GAME/'Hollow Knight Silksong_Data'/'Managed'/'Assembly-CSharp.dll'
GATES={'FastTravelLocations':('bellway','door_fastTravelExit'),
       'TubeTravelLocations':('tube','door_tubeEnter'),
       'BaySubTravelLocations':('sub','door_fastTravelExit')}


def main():
    rooms=json.loads((BASE/'rooms.json').read_bytes())
    special=json.loads((BASE/'special.json').read_bytes())
    dll=Path(sys.argv[1]) if len(sys.argv)>1 else DLL
    code=subprocess.run(['ilspycmd','-t','FastTravelScenes',str(dll)],check=True,capture_output=True,text=True).stdout
    index={key:[] for key,_ in GATES.values()}
    pattern=r'(FastTravelLocations|TubeTravelLocations|BaySubTravelLocations)\.(\w+),\s+"([^"]+)"'
    for family,label,room in re.findall(pattern,code):
        system,gate=GATES[family]
        if system=='tube':
            assert any(s.get('entryDefault')==gate for s in special[room]),room
        if system=='sub':
            assert any(g['target']=='Bay_Submersible' for g in rooms[room]['gates']),room
        found=False
        for g in rooms[room]['gates']:
            if g['name']!=gate:continue
            found=True
            index[system].append(dict(label=label,room=room,id=g['id'],name=gate,x=g['x'],y=g['y'],active=g['active'],parent=g['parent']))
        assert found,room
    assert all(index.values())
    (BASE/'travel.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
    rows=[dict(system=system,**row) for system,entries in index.items() for row in entries]
    with (BASE/'travel.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print({system:len(set(o['room'] for o in entries)) for system,entries in index.items()})


if __name__=='__main__':
    main()
