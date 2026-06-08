"""Extract data only into a new local evaluation folder; never alter originals."""
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from evaluation.answer_key import FAMILIES

DEST=ROOT/'evaluation/data'
NAMES={'assignment1':'Assignment1.zip','assignment2':'assignment2.zip','assignment3':'assignment3.zip',
       'assignment4':'Assignment4.zip','week2':'week2.zip','week3':'week3.zip','week4':'week4.zip','week7':'week7.zip',
       'final_spectrogram':'week16_final.zip','final_detection':'week16_final.zip',
       'mid_transfer':'week8_midterm.zip','mid_cnn':'week8_midterm.zip'}


def main():
    source=ROOT.parent/'인공지능'; manifest={}
    for family,name in NAMES.items():
        archive=next(source.rglob(name));out=DEST/family;out.mkdir(parents=True,exist_ok=True);files=[]
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                path=PurePosixPath(member.filename)
                if path.is_absolute() or '..' in path.parts:raise ValueError('Unsafe archive member')
                if member.is_dir() or path.suffix.lower() not in ('.mat','.jpg','.jpeg','.png'):continue
                target=out.joinpath(*path.parts)
                if not target.resolve().is_relative_to(out.resolve()):raise ValueError('Unsafe extraction target')
                if not target.exists():
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(member) as src,target.open('wb') as dst:shutil.copyfileobj(src,dst)
                files.append(str(path))
        if family in ('week2','final_detection'):
            target=out/'petImages'
            if not target.exists():shutil.copytree(ROOT.parent/'petImages',target)
        manifest[family]={'directory':str(out),'source_archive':str(archive),'files':files}
        print(family,len(files),flush=True)
    (ROOT/'evaluation/assets.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
