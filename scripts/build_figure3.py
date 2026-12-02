"""Build an editable paper diagram from inspected code; no model execution."""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/figures/figure-3"
OUT.mkdir(parents=True, exist_ok=True)
parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="178mm" height="152.571mm" viewBox="0 0 1400 1200" role="img" aria-labelledby="title desc">
<title id="title">PPO-Clip 정책 갱신과 가치층 학습</title>
<desc id="desc">저장 입력을 현재 모델에 다시 제공한다. 수집 당시 확률과 고정 advantage는 정책 손실에, 실제 누적 보상은 가치 손실에 사용한다. 정책 손실은 행동 선택 모델 전체로, 가치 손실은 detach 이후 가치층으로만 역전파한다.</desc>
<defs>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="#202a33"/></marker>
<marker id="grad" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="#466b88"/></marker>
</defs>
<style>text{font-family:'Malgun Gothic',Arial,sans-serif;fill:#17212a;text-anchor:middle}.math{font-family:'Cambria Math','Malgun Gothic',serif}</style>
<rect width="1400" height="1200" fill="white"/>''']


def text(x, y, s, size=25, bold=False, anchor="middle", rotate=None):
    rotation = f' transform="rotate({rotate} {x} {y})"' if rotate else ""
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" style="text-anchor:{anchor}"{rotation}>{escape(s)}</text>')


def math(x, y, runs, size=27):
    body = ""
    for content, shift in runs:
        attrs = f' baseline-shift="{shift}" font-size="{size * .75:g}"' if shift else f' baseline-shift="baseline" font-size="{size}"'
        body += f'<tspan{attrs}>{escape(content)}</tspan>'
    parts.append(f'<text class="math" x="{x}" y="{y}">{body}</text>')


def rect(x, y, w, h, fill="#ffffff", stroke="#293641", dashed=False):
    dash = ' stroke-dasharray="7 6"' if dashed else ""
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5"{dash}/>')


def box(x, y, w, h, lines, sizes=None, fill="#ffffff", dashed=False):
    rect(x, y, w, h, fill, dashed=dashed)
    gap = 33
    first = y + h / 2 - (len(lines) - 1) * gap / 2 + 9
    for i, line in enumerate(lines):
        text(x + w / 2, first + i * gap, line, (sizes or [25] * len(lines))[i], bold=i == 0)


def wire(d, gradient=False, arrow=True):
    color = "#466b88" if gradient else "#202a33"
    dash = ' stroke-dasharray="8 7"' if gradient else ""
    marker = f' marker-end="url(#{"grad" if gradient else "arrow"})"' if arrow else ""
    parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"{dash}{marker}/>')


# Current-input path. The selected action is not part of the model input.
text(700, 35, "저장한 입력을 현재 가중치로 다시 처리", 28, True)
box(70, 100, 250, 80, ["저장한 입력 Xₜ", "관측·후보·관련 정보"], [25, 23], fill="#f5f6f7")
wire("M320 140 H420")
box(420, 100, 580, 80, ["공통 입력 처리·encoder", "임베딩·투영 · encoder ×3 · 최종 LayerNorm"], [28, 24], fill="#e9f0f6")
wire("M700 180 V225 H360 V300")
wire("M700 225 H1040 V300")
text(480, 274, "정책 경로", 27, True)
text(1160, 274, "가치 경로", 27, True)
box(140, 300, 440, 70, ["ACTION 표현 · 후보별 128차원"], [27], fill="#f3f6f8")
box(820, 300, 440, 70, ["CONTEXT 표현 · 128차원"], [27], fill="#f3f6f8")
wire("M360 370 V415")
wire("M1040 370 V415")
box(140, 415, 440, 80, ["공유 점수층 · 후보 패딩 마스크", "Softmax"], [26, 25])
box(820, 415, 440, 60, ["기울기 차단: sg / detach"], [27], fill="#f0f1f3")
wire("M360 495 V550")
wire("M1040 475 V550")
rect(140, 550, 440, 90)
text(360, 583, "수집한 행동 aₜ의 현재 확률", 26, True)
math(360, 622, [("π", None), ("θ", "sub"), ("(aₜ | Xₜ)", None)], 28)
rect(820, 550, 440, 90, "#e9f0f6")
text(1040, 583, "선형 가치층 φ · 128 → 1", 26, True)
math(1040, 622, [("V", None), ("θ,φ", "sub"), ("(Xₜ)", None)], 28)

# Fixed collection quantities feed the losses, not the current network.
box(80, 740, 240, 90, ["수집 당시 행동 확률", "고정"], [24, 23], fill="#f5f6f7", dashed=True)
box(350, 740, 270, 90, ["확률비 ρₜ", "현재 / 수집 당시"], [27, 24])
wire("M320 785 H350")
wire("M360 640 V685 H485 V740")
rect(80, 895, 240, 95, "#f5f6f7", dashed=True)
text(200, 929, "고정 advantage", 25, True)
math(200, 969, [("Âₜ = Gₜ − V", None), ("old", "sub"), ("(Xₜ)", None)], 24)
box(350, 895, 270, 95, ["PPO-Clip", "정책 손실"], [28, 27], fill="#edf3f7")
wire("M485 830 V895")
wire("M320 942 H350")
box(720, 740, 220, 90, ["실제 누적 보상", "Gₜ · 고정"], [24, 25], fill="#f5f6f7", dashed=True)
box(980, 740, 280, 90, ["가치 손실(MSE)", "현재 예측과 Gₜ 비교"], [27, 24], fill="#edf3f7")
wire("M1040 640 V685 H1120 V740")
wire("M940 785 H980")

# Gradient paths are intentionally separate: theta and phi have two optimizers.
wire("M485 990 V1050 H30 V60 H700 V100", gradient=True)
wire("M30 455 H140", gradient=True)
text(245, 1031, "정책 손실: θ 전체 갱신", 25)
wire("M1260 785 H1330 V595 H1260", gradient=True)
text(1365, 691, "가치 손실: φ만 갱신", 24, rotate=90)
text(1040, 906, "가치 손실의 기울기는", 25)
text(1040, 942, "CONTEXT·encoder로 전달하지 않음", 25)

wire("M60 1100 H1350", arrow=False)
text(60, 1140, "실선: 값 전달 · 점선 화살표: 기울기 전달 · θ: 행동 선택 모델 · φ: 가치층", 23, anchor="start")
text(60, 1177, "수집 당시 확률·가치 예측과 Gₜ는 고정. RL 수집·갱신에서 dropout 비활성화.", 23, anchor="start")
parts.append("</svg>")
svg = "\n".join(parts) + "\n"
(OUT / "figure-3-ppo-learning.svg").write_text(svg, encoding="utf-8")
html = '<!doctype html><html lang="ko"><meta charset="utf-8"><style>@page{size:178mm 152.571mm;margin:0}html,body{margin:0;padding:0;background:white}svg{display:block;width:1400px;height:1200px}@media print{svg{width:178mm;height:152.571mm}}</style><body>' + svg + '</body></html>'
(OUT / "figure-3-ppo-learning.html").write_text(html, encoding="utf-8")
print(OUT / "figure-3-ppo-learning.svg")
