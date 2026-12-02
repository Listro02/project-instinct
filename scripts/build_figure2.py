"""Create editable scientific SVG; standard library only, no model execution."""
from pathlib import Path
from html import escape

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/figures/figure-2';OUT.mkdir(parents=True,exist_ok=True)
parts=['''<svg xmlns="http://www.w3.org/2000/svg" width="178mm" height="189.443mm" viewBox="0 0 1400 1490" role="img" aria-labelledby="title desc">
<title id="title">후보 정보 기반 Transformer의 행동 선택 구조</title>
<desc id="desc">왼쪽 전체 처리 경로와 오른쪽 3회 반복되는 Pre-LN encoder 블록의 확대도. 두 잔차 연결, 최종 정규화, 후보 추출 및 패딩 제외를 표시한다.</desc>
<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="#202a33"/></marker></defs>
<style>text{font-family:'Malgun Gothic','Arial',sans-serif;fill:#17212a;text-anchor:middle} .wire{fill:none;stroke:#202a33;stroke-width:3;stroke-linejoin:round;stroke-linecap:round;marker-end:url(#arrow)} .box{stroke:#293641;stroke-width:2.5;fill:#fff} .annotation{fill:#374550} .note{font-size:24px}</style>
<rect width="1400" height="1490" fill="white"/>''']
def text(x,y,s,size=26,weight='normal',cls='',anchor='middle',rotate=None):
    transform=f' transform="rotate({rotate} {x} {y})"' if rotate else ''
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" class="{cls}" style="text-anchor:{anchor}"{transform}>{escape(s)}</text>')
def rect(x,y,w,h,fill='#ffffff',radius=10,stroke='#293641',sw=2.5,dash=None):
    ds=f' stroke-dasharray="{dash}"' if dash else ''
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{ds}/>')
def box(x,y,w,h,lines,fill='#ffffff',sizes=None):
    rect(x,y,w,h,fill)
    gap=35;first=y+h/2-(len(lines)-1)*gap/2+9
    for i,line in enumerate(lines):text(x+w/2,first+i*gap,line,(sizes or [26]*len(lines))[i],weight='bold' if i==0 else 'normal')
def path(d,dash=None,arrow=True,color='#202a33',sw=3):
    ds=f' stroke-dasharray="{dash}"' if dash else ''
    mark=' marker-end="url(#arrow)"' if arrow else ''
    parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"{ds}{mark}/>')
def plus(x,y):
    parts.append(f'<circle cx="{x}" cy="{y}" r="24" fill="white" stroke="#293641" stroke-width="2.5"/>')
    text(x,y+10,'+',34)
def hidden_label(y,prefix,exponent):
    parts.append(f'<text x="1060" y="{y}" font-size="26">{escape(prefix)} H<tspan baseline-shift="super" font-size="19.5">{escape(exponent)}</tspan><tspan baseline-shift="baseline" font-size="26">: N × 128</tspan></text>')

text(330,48,'전체 행동 선택 경로',30,'bold')
text(1060,48,'Pre-LN encoder 블록 확대',30,'bold')
box(80,95,500,95,['입력 레코드','현재 관측·관련 정보·행동 후보'],sizes=[27,24])
path('M330 190 V225')
box(80,225,500,115,['필드별 벡터화·종류별 투영','레코드 종류 임베딩 더하기'],sizes=[27,25])
path('M330 340 V420')
text(350,386,'X: N × 128',26,anchor='start')
rect(104,436,500,112,fill='#f2f5f7',stroke='#6a7680')
rect(92,428,500,112,fill='#f2f5f7',stroke='#6a7680')
box(80,420,500,112,['Transformer encoder × 3','d = 128 · 4 heads · FFN = 512'],fill='#e9f0f6',sizes=[28,24])
path('M330 532 V620')
text(350,581,'N × 128',25,anchor='start')
box(80,620,500,70,['최종 LayerNorm'],sizes=[28])
path('M330 690 V750')
box(80,750,500,95,['행동 후보 표현 추출','N × 128 → M × 128'],sizes=[28,25])
path('M330 845 V890')
box(80,890,500,70,['공유 선형 점수층 128 → 1'],sizes=[27])
path('M330 960 V1005')
text(350,992,'후보별 logits',24,anchor='start')
box(80,1005,500,85,['후보 패딩 마스크','패딩 후보의 logit → −∞'],sizes=[27,25])
path('M330 1090 V1130')
box(80,1130,500,65,['Softmax'],sizes=[29])
path('M330 1195 V1270')
text(350,1244,'M개 선택 확률',25,anchor='start')
box(80,1270,500,100,['주평가: 최대 점수 후보 선택','공통 실행 계층에 행동 반환'],sizes=[26,25])

# A dashed link indicates magnification, not another data path.
path('M608 478 H775',dash='8 7',arrow=False,color='#667783',sw=2.5)
text(687,461,'블록 확대',23,cls='annotation')

# LayerNorm is before each sublayer; the entire block repeats three times.
rect(780,95,570,1135,fill='#fafbfc',radius=18,sw=2.8)
hidden_label(145,'블록 입력','ℓ−1')
path('M1060 165 V230')
box(890,230,340,65,['LayerNorm'],fill='#f1f3f5',sizes=[27])
path('M1060 295 V325')
box(870,325,380,125,['Multi-head self-attention','4 heads · head dim = 32','패딩 K/V 제외 · Dropout'],fill='#e9f0f6',sizes=[26,24,23])
path('M1060 450 V475')
box(905,475,310,60,['Dropout'],sizes=[26])
path('M1060 535 V566')
path('M1060 193 H820 V590 H1036')
text(804,394,'잔차 연결',24,rotate=-90)
plus(1060,590)
path('M1060 614 V660')
box(890,660,340,65,['LayerNorm'],fill='#f1f3f5',sizes=[27])
path('M1060 725 V765')
rect(870,765,380,205,fill='#f4f6f8')
text(1060,802,'Feed-forward network',26,'bold')
text(1060,849,'Linear 128 → 512',26)
text(1060,895,'ReLU → Dropout',26)
text(1060,941,'Linear 512 → 128',26)
path('M1060 970 V1005')
box(905,1005,310,60,['Dropout'],sizes=[26])
path('M1060 1065 V1101')
path('M1060 635 H1290 V1125 H1084')
text(1317,876,'잔차 연결',24,rotate=90)
plus(1060,1125)
path('M1060 1149 V1180')
hidden_label(1210,'블록 출력','ℓ')

# Record padding is marked inside attention to avoid crossing the residual wire.
# Candidate padding is mapped to -infinity after the scalar score layer.

text(1060,1291,'블록 전체를 3회 순차 적용',25,'bold')
text(1060,1332,'층마다 독립적인 매개변수',24)
text(1060,1373,'위치 인코딩·인과 마스크 없음',24)
path('M60 1405 H1350',arrow=False,color='#99a4ad',sw=1.6)
text(60,1440,'N: 실제 레코드 수 · M: 현재 행동 후보 수 · 배치 축 생략',24,anchor='start')
text(60,1475,'Dropout: BC 훈련 p = 0.1, 개발 검증·추론에서는 비활성화. 패딩은 배치 처리에 적용.',23,anchor='start')
parts.append('</svg>')
svg='\n'.join(parts)+'\n'
target=OUT/'figure-2-policy-architecture.svg';target.write_text(svg,encoding='utf-8')
html='<!doctype html><html lang="ko"><meta charset="utf-8"><style>@page{size:178mm 189.443mm;margin:0}html,body{margin:0;padding:0;background:white}svg{display:block;width:1400px;height:1490px}@media print{svg{width:178mm;height:189.443mm}}</style><body>'+svg+'</body></html>'
(OUT/'figure-2-policy-architecture.html').write_text(html,encoding='utf-8')
print(target)
