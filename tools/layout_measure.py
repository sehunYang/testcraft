# -*- coding: utf-8 -*-
"""시험지를 한글로 PDF로 그려 인쇄 높이를 잰다(2026-11-27, 2026-11-30 균등 정렬 app/paper_layout.py).

HML은 수식 크기를 한글이 다시 계산한 뒤에 그린다(실제 출력과 같은 높이). HWPX는 그대로 그린다.
사용: python tools/layout_measure.py <시험지.hml|.hwpx> <결과.pdf>
한글 COM은 동시에 몰면 안 되므로 서버는 HWP 변환 잠금 안에서 이 스크립트를 따로 띄운다.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / '.runtime/packages')]


def render_pdf(source, destination):
    spec = importlib.util.spec_from_file_location('hwp_recalc', ROOT / 'tools' / '수식크기_재계산.py')
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file(): raise FileNotFoundError(f'파일을 찾을 수 없습니다: {source}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix.lower() == '.hml':
        helper.convert_one(source, destination, 'PDF')
        return destination
    hwp = helper._new_isolated_hwp()
    try:
        if not hwp.open(str(source)): raise RuntimeError(f'한글이 문서를 열지 못했습니다: {source.name}')
        if not hwp.save_as(str(destination), format='PDF'): raise RuntimeError('PDF 저장에 실패했습니다.')
    finally:
        try: hwp.clear()
        except Exception: pass
        hwp.quit(save=False)
    if not destination.is_file() or destination.stat().st_size == 0: raise RuntimeError('PDF가 비어 있습니다.')
    return destination


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print('사용: layout_measure.py <시험지.hwpx> <결과.pdf>', file=sys.stderr); return 2
    try:
        print('PDF 저장 완료:', render_pdf(*args), flush=True); return 0
    except Exception as exc:
        print(f'배치 측정 실패: {exc}', file=sys.stderr, flush=True); return 1


if __name__ == '__main__':
    sys.exit(main())
