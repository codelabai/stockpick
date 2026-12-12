"""Streamlit Community Cloud 배포용 진입점.

Streamlit Cloud 는 requirements.txt 를 진입점 파일과 같은 폴더에서 찾으므로 저장소 루트에 둔다.
로컬에서는 `streamlit run ui/app.py` 를 써도 동작이 같다.

경로는 ui/app.py 안의 sys.path 보정만 믿지 않고 진입점에서 먼저 넣는다 — Cloud 에서는
runpy 경유 실행 환경이 로컬과 달라 ui/ 가 경로에 잡히지 않는 경우가 있었다.
"""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for p in (str(ROOT / "ui"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

runpy.run_path(str(ROOT / "ui" / "app.py"), run_name="__main__")
