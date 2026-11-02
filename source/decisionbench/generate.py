"""Owned, rule-derived Korean synthetic v1 data. Importing this module writes nothing."""
import random
from collections import Counter

if __package__:
    from . import core
else:
    import core


VERSION = 'synthetic-ko-business-v1'
SEED = 20261102
DOMAINS = ('유통·전자상거래', '제조·물류', '정보기술·클라우드', '금융·보험 행정·고객지원', '숙박·여행')
ROLES = ('마케팅', '인사', '영업', '기술', '서비스')
WORK = (
    ('계절 행사 안내 발송', '매장 직원 업무 교육', '도매 주문 견적 검토', '상품 목록 동기화', '교환 문의 접수'),
    ('협력사 전시 자료 발송', '창고 안전 절차 교육', '운송 계약 견적 검토', '설비 점검 기록 수집', '배송 지연 문의 접수'),
    ('온라인 설명회 안내 발송', '운영자 모의 장애 교육', '사용량 계약 견적 검토', '시험 서버 자료 이전', '계정 복구 문의 접수'),
    ('가상 상품 설명회 안내', '행정 서류 처리 교육', '법인 상담 일정 준비', '내부 서식 자료 이전', '증명서 발급 문의 접수'),
    ('비수기 숙박 안내 발송', '예약 담당자 업무 교육', '단체 여행 견적 검토', '객실 상태 자료 이전', '일정 변경 문의 접수'),
)
LABELS = ('하늘', '바다', '들판')
LEVELS = [dict(label=label, description=f'아래 네 조건 가운데 {i}개를 충족합니다.')
          for i, label in enumerate(('미충족', '하나 충족', '둘 충족', '셋 충족', '모두 충족'))]
CHOICES = [dict(value=value, description=description) for value, description in (
    ('진행', '필수 조건을 모두 충족하여 다음 절차를 계속합니다.'),
    ('보완', '첫 조건은 충족했지만 나머지에 빠진 항목이 있어 보완합니다.'),
    ('보류', '첫 조건을 충족하지 못하여 이번 절차를 보류합니다.'))]
SUBTYPES = ('chart', 'form_table', 'schematic')


def _conditions(style):
    quantity = '실적에서 제외 건수를 뺀 값이 목표 이상' if style in (1, 2) else '실적이 목표 이상'
    if style == 3:
        quantity = '실적에서 제외 건수를 뺀 값이 목표 이상이거나 대체 경로가 열려 있음'
    return (
        (quantity, '접수시각이 마감시각 이내', '중단 표시가 없음', '첨부가 확인됨'),
        (quantity, '재작업 건수가 허용 이하', '중단 표시가 없음', '첨부가 확인됨'),
        (quantity, '접수시각이 마감시각 이내', '재작업 건수가 허용 이하', '중단 표시가 없음'),
        (quantity, '접수시각이 마감시각 이내', '중단 표시가 없음', '첨부가 확인됨'),
        (quantity, '접수시각이 마감시각 이내', '재작업 건수가 허용 이하', '첨부가 확인됨'),
    )[style]


def _checks(metrics, style):
    net = metrics['quantity'] - metrics['excluded']
    amount = net >= metrics['target'] if style in (1, 2, 3) else metrics['quantity'] >= metrics['target']
    if style == 3:
        amount = amount or metrics['backup']
    time = metrics['received'] <= metrics['deadline']
    errors = metrics['rework'] <= metrics['allowance']
    clear, attached = not metrics['blocked'], metrics['attached']
    return ((amount, time, clear, attached), (amount, errors, clear, attached),
            (amount, time, errors, clear), (amount, time, clear, attached),
            (amount, time, errors, attached))[style]


def _metrics(rng, style, passed):
    target, excluded = rng.randint(45, 180), rng.randint(0, 8)
    good_quantity = passed[0]
    backup = style == 3 and good_quantity and rng.choice((False, True))
    enough = good_quantity and not backup
    quantity = target + rng.choice((0, 1, 7)) if enough else target - rng.choice((1, 3, 9))
    if style in (1, 2, 3):
        quantity += excluded
    deadline = rng.randrange(14 * 60, 19 * 60, 15)
    time_ok = passed[1] if style != 1 else rng.choice((False, True))
    received = deadline - rng.choice((0, 1, 15)) if time_ok else deadline + rng.choice((1, 5, 30))
    error_ok = passed[1] if style == 1 else passed[2] if style in (2, 4) else rng.choice((False, True))
    allowance = rng.randint(0, 6)
    rework = rng.randint(0, allowance) if error_ok else allowance + rng.randint(1, 3)
    blocked = not passed[3] if style == 2 else not passed[2] if style != 4 else rng.choice((False, True))
    attached = passed[3] if style != 2 else rng.choice((False, True))
    return dict(quantity=quantity, excluded=excluded, target=target, deadline=deadline, received=received,
                rework=rework, allowance=allowance, blocked=blocked, attached=attached,
                backup=backup if style == 3 else rng.choice((False, True)))


def _clock(minutes):
    return f'{minutes // 60:02}:{minutes % 60:02}'


def _evidence(metrics):
    return [f'실적 {metrics["quantity"]}건', f'제외 {metrics["excluded"]}건',
            f'목표 {metrics["target"]}건', f'마감시각 {_clock(metrics["deadline"])}',
            f'접수시각 {_clock(metrics["received"])}', f'재작업 {metrics["rework"]}건',
            f'허용 {metrics["allowance"]}건', '중단 표시 ' + ('있음' if metrics['blocked'] else '없음'),
            '첨부 ' + ('확인됨' if metrics['attached'] else '미확인'),
            '대체 경로 ' + ('열림' if metrics['backup'] else '닫힘')]


def plan_cases(seed=SEED):
    """Return 4,500 model inputs and separate QA facts; no images or files are written."""
    rng = random.Random(seed)
    pairs = []
    for task in ('predicate', 'choice', 'score'):
        for modality in ('text', 'image'):
            count = (240 if modality == 'text' else 60) if task == 'score' else (1200 if modality == 'text' else 300)
            outcomes = {}
            for style in range(5):
                values = [i % (2 if task == 'predicate' else 3) for i in range(count // 5)]
                rng.shuffle(values)
                outcomes[style] = iter(values)
            for index in range(count):
                style = index % 5
                context = (index // 5 + style * 7) % 25
                domain, role = divmod(context, 5)
                title = WORK[domain][role]
                conditions = _conditions(style)
                rule = ' '.join(f'{i + 1}) {condition}.' for i, condition in enumerate(conditions))
                scenario = (f'가상 기업의 {title} 업무입니다. 아래 규칙은 이 사례만의 내부 운영 규칙이며 '
                            '실제 법률이나 개인의 권리를 판단하지 않습니다. 같은 날의 시각을 비교하며 경계값도 충족에 포함합니다.')
                instruction = f'내부 규칙: {rule} 명시하지 않은 필드는 판단에서 제외합니다. '
                instruction += {
                    'predicate': '검토 대상을 다음 절차로 넘겨도 되는지요? 네 조건이 모두 맞지 않으면 넘기지 않습니다.',
                    'choice': '첫 조건이 안 맞으면 보류가 우선입니다. 네 조건 모두 맞으면 진행, 그 밖에는 보완을 골라 주세요.',
                    'score': '충족한 조건 한 개마다 1점으로, 네 조건의 충족 개수를 기준으로 후보들의 우선순위를 비교해 주세요.',
                }[task]
                group = f'g_{rng.getrandbits(96):024x}' if task == 'score' else None
                scores = list(range(5)) if task == 'score' else [next(outcomes[style])]
                rng.shuffle(scores)
                for candidate, outcome in enumerate(scores):
                    if task == 'score':
                        selected = set(rng.sample(range(4), outcome))
                        flags = [i in selected for i in range(4)]
                    elif task == 'predicate':
                        selected = set(range(4)) if outcome else set(rng.sample(range(4), rng.randrange(4)))
                        flags = [i in selected for i in range(4)]
                    elif outcome == 0:
                        flags = [True] * 4
                    elif outcome == 1:
                        selected = set(rng.sample(range(1, 4), rng.randrange(3)))
                        flags = [True] + [i in selected for i in range(1, 4)]
                    else:
                        flags = [False] + [rng.choice((False, True)) for _ in range(3)]
                    metrics = _metrics(rng, style, flags)
                    checks = _checks(metrics, style)
                    if list(checks) != flags:
                        raise AssertionError('Source facts contradict the internal rule')
                    identifier = f'c_{rng.getrandbits(96):024x}'
                    target_label = rng.choice(LABELS)
                    evidence = _evidence(metrics)
                    rng.shuffle(evidence)
                    note = f'참고로 전월 문의는 {rng.randint(10, 999)}건이며 안내판 색은 {rng.choice(("남색", "초록색", "주황색"))}입니다.'
                    request = f'{title} 중 검토 대상은 {target_label} 묶음입니다.'
                    if modality == 'image':
                        body = request + ' 첨부 현황도의 대상 이름을 찾아 수치와 상태를 직접 읽어 주세요. 다른 묶음을 대신 판단하지 말아 주세요.'
                    else:
                        joined = ' / '.join(evidence)
                        body = (
                            f'{request}\n담당자가 남긴 메모입니다: {joined}.\n{note} 처리 가능 여부를 살펴 주시겠어요?',
                            f'{note}\n{request}\n접수 기록\n' + '\n'.join('· ' + item for item in evidence) + '\n누락된 조건이 없다고 가정하지 마세요.',
                            f'업무 인계: {request} {joined}. {note} 앞서 받았다는 말만으로 마감 준수로 보지 말아 주세요.',
                            f'확인 부탁드립니다. {request}\n{joined}\n{note} 대체 경로가 닫혔다고 실적까지 없는 것은 아닙니다.',
                            f'{request}\n담당자 질문: 바로 넘기지 않아도 괜찮으니 내부 기준대로 봐 주세요.\n{joined}\n{note}',
                        )[style]
                    case = dict(id=identifier, family_id=f'f_{context:02}_{style}',
                                split='dev' if style == 0 else 'test', modality=modality, task=task,
                                domain=DOMAINS[domain], role=ROLES[role], scenario=scenario,
                                instructions=instruction, input=body,
                                provenance='소유권을 가진 프로그램으로 만든 가상 업무 자료이며 외부 수집 자료가 아닙니다.')
                    if task == 'choice':
                        case['choices'] = [dict(option) for option in CHOICES]
                        rng.shuffle(case['choices'])
                    if task == 'score':
                        case.update(levels=[dict(level) for level in LEVELS], ranking_group=group)
                    expected = {'predicate': all(checks)} if task == 'predicate' else (
                        {'choice': '보류' if not checks[0] else '진행' if all(checks) else '보완'} if task == 'choice'
                        else {'score_level': sum(checks)})
                    fact = dict(id=identifier, qa_basis='rule_derived_not_model_reference', style=style,
                                target_label=target_label, metrics=metrics, criteria=list(checks), expected=expected,
                                source='owned_programmatic_generation')
                    if modality == 'image':
                        subtype = SUBTYPES[(index * (5 if task == 'score' else 1) + candidate) % 3]
                        case.update(images=[f'images/{identifier}.png'], image_language='한국어')
                        rows = [(label, metrics if label == target_label else _metrics(
                            rng, style, [rng.choice((False, True)) for _ in range(4)])) for label in LABELS]
                        rng.shuffle(rows)
                        fact.update(image_subtype=subtype, rows=[dict(label=label, metrics=value) for label, value in rows])
                    pairs.append((case, fact))
    rng.shuffle(pairs)
    cases, facts = map(list, zip(*pairs))
    if len({case['input'] for case in cases if case['modality'] == 'text'}) != 3600:
        raise AssertionError('Duplicate text evidence')
    return cases, facts


def render_image(case, fact_record, path):
    """Render raw source evidence, never the derived conditions or QA outcome."""
    from pathlib import Path
    from PIL import Image, ImageDraw, ImageFont

    if case['id'] != fact_record['id'] or case['modality'] != 'image':
        raise ValueError('Image case and QA source facts do not match')
    style, subtype = fact_record['style'], fact_record['image_subtype']
    metrics, rows = fact_record['metrics'], fact_record['rows']
    color, pale = (('#205493', '#edf4fd'), ('#225c43', '#ecf6ef'), ('#704288', '#f6effa'),
                   ('#894310', '#fff3e7'), ('#235e69', '#eaf6f7'))[style]
    image = Image.new('RGB', (1000, 700), '#ffffff')
    draw = ImageDraw.Draw(image)
    fonts = {size: ImageFont.truetype('C:/Windows/Fonts/malgun.ttf', size) for size in (17, 19, 21, 24, 30)}
    bold = ImageFont.truetype('C:/Windows/Fonts/malgunbd.ttf', 30)

    def text(x, y, value, size=21, fill='#17202b'):
        font = fonts[size]
        box = draw.textbbox((x, y), value, font=font)
        if box[2] > 982 or box[3] > 680:
            raise ValueError('Image label would be clipped')
        draw.text((x, y), value, font=font, fill=fill)

    draw.rectangle((0, 0, 1000, 94), fill=pale)
    draw.text((28, 16), case['domain'] + ' · ' + case['role'], font=bold, fill=color)
    text(30, 57, f'검토 대상: {fact_record["target_label"]} 묶음 · 동일 날짜 업무 현황', 21)

    def state_cards(y):
        states = [('중단 표시', '있음' if metrics['blocked'] else '없음'),
                  ('첨부', '확인됨' if metrics['attached'] else '미확인'),
                  ('대체 경로', '열림' if metrics['backup'] else '닫힘')]
        for index, (name, value) in enumerate(states):
            x = 32 + index * 324
            draw.rounded_rectangle((x, y, x + 292, y + 116), radius=15, fill=pale, outline=color, width=2)
            if index == 0:
                draw.polygon(((x + 22, y + 18), (x + 44, y + 58), (x, y + 58)), outline=color, width=3)
            elif index == 1:
                draw.rectangle((x + 8, y + 20, x + 35, y + 58), outline=color, width=3)
                draw.line((x + 14, y + 31, x + 29, y + 31), fill=color, width=2)
            else:
                draw.line((x + 5, y + 47, x + 33, y + 23), fill=color, width=4)
                draw.line((x + 5, y + 47, x + 33, y + 63), fill=color, width=4)
            text(x + 58, y + 16, name, 21)
            text(x + 58, y + 57, value, 24)

    if subtype == 'chart':
        text(35, 112, '업무량 비교 · 단위: 건', 24)
        draw.rectangle((35, 155, 53, 171), fill=color)
        text(62, 149, '실적', 19)
        draw.rectangle((150, 155, 168, 171), fill='#8d694b')
        text(177, 149, '제외', 19)
        maximum = max(row['metrics']['quantity'] for row in rows) + 20
        if style in (0, 2):
            for index, row in enumerate(rows):
                y, value = 218 + index * 119, row['metrics']
                text(35, y - 28, row['label'], 21)
                for offset, key, ink in ((0, 'quantity', color), (34, 'excluded', '#8d694b')):
                    width = max(2, value[key] / maximum * 405)
                    draw.rectangle((110, y + offset, 110 + width, y + offset + 22), fill=ink)
                    text(120 + width, y + offset - 4, str(value[key]), 19)
        else:
            draw.line((65, 500, 606, 500), fill='#57616b', width=2)
            previous = None
            for index, row in enumerate(rows):
                x, value = 134 + index * 180, row['metrics']
                qy = 500 - value['quantity'] / maximum * 270
                if style == 1:
                    draw.rectangle((x - 35, qy, x + 15, 500), fill=color)
                elif style == 3:
                    if previous:
                        draw.line((*previous, x, qy), fill=color, width=4)
                    draw.ellipse((x - 8, qy - 8, x + 8, qy + 8), fill=color)
                    previous = (x, qy)
                else:
                    draw.line((x, 500, x, qy), fill=color, width=5)
                    draw.ellipse((x - 12, qy - 12, x + 12, qy + 12), fill=color)
                ey = 500 - value['excluded'] / maximum * 270
                draw.rectangle((x + 24, ey, x + 42, 500), fill='#8d694b')
                text(x - 28, qy - 35, str(value['quantity']), 19)
                text(x + 18, ey - 31, str(value['excluded']), 17)
                text(x - 30, 517, row['label'], 21)
        draw.rounded_rectangle((650, 121, 970, 588), radius=14, fill=pale, outline=color, width=2)
        text(672, 135, fact_record['target_label'] + ' 묶음 세부 기록', 24)
        details = _evidence(metrics)[2:]
        for index, value in enumerate(details):
            text(674, 186 + index * 45, value, 21)
        text(35, 608, '막대·점의 숫자는 원자료이며, 처리 결과를 표시하지 않습니다.', 21)
    elif subtype == 'form_table':
        columns = [('구분', None), ('실적', 'quantity'), ('제외', 'excluded'), ('목표', 'target'),
                   ('접수', 'received'), ('마감', 'deadline'), ('재작업/허용', 'rework')]
        if style in (1, 3):
            columns = columns[:1] + columns[3:6] + columns[1:3] + columns[6:]
        text(35, 110, '업무 접수 대장 · 수량 단위: 건', 24)
        widths = [115, 120, 120, 120, 120, 120, 220]
        x = 32
        for (header, key), width in zip(columns, widths):
            draw.rectangle((x, 165, x + width, 220), fill=color)
            text(x + 12, 177, header, 19, '#ffffff')
            for index, row in enumerate(rows):
                y = 220 + index * 63
                draw.rectangle((x, y, x + width, y + 63), fill=pale if index % 2 == style % 2 else '#ffffff', outline='#acb5be')
                value = row['label'] if key is None else row['metrics'][key]
                if key in ('received', 'deadline'):
                    value = _clock(value)
                if key == 'rework':
                    value = f'{value} / {row["metrics"]["allowance"]}'
                text(x + 14, y + 17, str(value), 21)
            x += width
        text(35, 431, '대상 묶음의 상태 표식', 24)
        state_cards(477)
        text(35, 625, '다른 묶음의 기록과 대상 기록을 섞지 말아 주세요.', 21)
    elif subtype == 'schematic':
        text(35, 110, '공정 현황도 · 수량 단위: 건', 24)
        centers = [(174, 279), (500, 236 if style % 2 else 279), (826, 279)]
        for index in range(2):
            x1, y1 = centers[index]
            x2, y2 = centers[index + 1]
            draw.line((x1 + 132, y1, x2 - 132, y2), fill=color, width=4)
            draw.polygon(((x2 - 132, y2), (x2 - 145, y2 - 8), (x2 - 145, y2 + 8)), fill=color)
        labels = [('집계', [f'실적 {metrics["quantity"]}건', f'목표 {metrics["target"]}건']),
                  ('분리·재작업', [f'제외 {metrics["excluded"]}건', f'재작업 {metrics["rework"]}건', f'허용 {metrics["allowance"]}건']),
                  ('접수 시각', [f'접수 {_clock(metrics["received"])}', f'마감 {_clock(metrics["deadline"])}'])]
        for index, ((cx, cy), (name, values)) in enumerate(zip(centers, labels)):
            x, y = cx - 132, cy - 75
            draw.rounded_rectangle((x, y, x + 264, y + 206), radius=22 if style < 3 else 3, fill=pale, outline=color, width=3)
            text(x + 17, y + 12, name, 24)
            for line, value in enumerate(values):
                text(x + 17, y + 57 + line * 34, value, 21)
            if index == 0:
                for token in range(metrics['quantity'] // 10):
                    tx = x + 18 + token % 10 * 21
                    ty = y + 142 + token // 10 * 20
                    draw.rectangle((tx, ty, tx + 13, ty + 12), fill=color)
        text(35, 455, '작은 사각형 하나는 실적 10건을 뜻하며 나머지는 숫자로 확인합니다.', 21)
        state_cards(507)
        text(35, 644, '연결선은 자료 흐름이며 승인 여부나 점수를 뜻하지 않습니다.', 19)
    else:
        raise ValueError('Unknown synthetic image subtype')
    with Path(path).open('xb') as handle:
        image.save(handle, format='PNG')


def generate_dataset(output_dir):
    """Publish a validated dataset only after every staged file is complete; never overwrite."""
    import hashlib
    import json
    import shutil
    import sys
    import tempfile
    from pathlib import Path
    from PIL import Image

    output = Path(output_dir).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f'Refusing to overwrite {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f'.{output.name}-building-', dir=output.parent))
    try:
        cases, facts = plan_cases()
        by_id = {fact['id']: fact for fact in facts}
        if len(by_id) != len(facts) or set(by_id) != {case['id'] for case in cases}:
            raise ValueError('QA source facts do not cover the dataset exactly once')
        (staging / 'images').mkdir()
        image_hashes = set()
        for case in cases:
            if case['modality'] == 'image':
                path = staging / case['images'][0]
                render_image(case, by_id[case['id']], path)
                with Image.open(path) as image:
                    if image.format != 'PNG' or image.mode != 'RGB' or not all(280 <= n <= 1568 for n in image.size):
                        raise ValueError('Invalid rendered image')
                    image.verify()
                fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
                if fingerprint in image_hashes:
                    raise ValueError('Duplicate image content; dataset was not published')
                image_hashes.add(fingerprint)
        units = core.validate_cases(cases, staging)
        for name, records in (('cases.jsonl', cases), ('facts.jsonl', facts)):
            with (staging / name).open('x', encoding='utf-8', newline='\n') as handle:
                for record in records:
                    handle.write(core.canonical(record) + '\n')
        files = []
        for path in sorted(staging.rglob('*')):
            if path.is_file():
                with path.open('rb') as handle:
                    fingerprint = hashlib.file_digest(handle, 'sha256').hexdigest()
                files.append(dict(path=path.relative_to(staging).as_posix(), sha256=fingerprint, bytes=path.stat().st_size))
        family_splits = {case['family_id']: case['split'] for case in cases}
        manifest = dict(
            complete=True,
            generation=dict(version=VERSION, seed=SEED, python=sys.version.split()[0], pillow=Image.__version__,
                            fonts={name: hashlib.sha256(Path('C:/Windows/Fonts', name).read_bytes()).hexdigest()
                                   for name in ('malgun.ttf', 'malgunbd.ttf')}),
            summary=core.dataset_summary(units),
            cross_counts=[dict(task=task, modality=modality, split=split, candidate_judgments=count)
                          for (task, modality, split), count in sorted(Counter(
                              (case['task'], case['modality'], case['split']) for case in cases).items())],
            family_splits=dict(sorted(family_splits.items())),
            family_split_counts=dict(Counter(family_splits.values())),
            image_subtypes=dict(Counter(fact['image_subtype'] for fact in facts if 'image_subtype' in fact)),
            image_content_duplicates=0,
            files=files,
            sha256_scope='manifest.json 자체를 제외한 모든 데이터 파일의 실제 바이트입니다.',
            provenance='직접 소유한 프로그램으로 생성한 합성 텍스트와 도형이며 외부 수집 자료가 없습니다.',
            image_content='도표·서식·표·공정 모식도만 사용하며 실제 사진은 없습니다.',
            human_validated=False,
            qa_facts=dict(path='facts.jsonl', excluded_from_model_input=True,
                          basis='내부 규칙으로 계산한 품질 점검값이며 기준 모델 답안이나 사람 검증 답안이 아닙니다.',
                          reference_policy='기준 모델은 cases.jsonl과 이미지만 독립적으로 판단하며 이 파일을 보지 않습니다.'),
            template_limitations=[
                '독립 표본 4500개가 아니라 25개 업무 맥락과 5개 문구·배치 계열의 조합을 재사용한 합성 자료입니다.',
                '가족은 업무 맥락과 문구·배치 계열의 조합입니다. 같은 가족은 개발과 테스트를 넘지 않습니다.',
                '개발은 첫 계열, 테스트는 나머지 네 계열입니다. 다른 가족도 공통 계산 규칙과 어휘를 공유합니다.',
                '조건 수 세기 중심의 제한된 운영 규칙이며 실제 업무 전반의 난도를 대표하지 않습니다.',
                '그림은 맑은 고딕 글자와 단순 도형만 사용합니다. 실제 사진이나 현실 시각 자료로의 일반화를 보장하지 않습니다.',
                '같은 시드·생성기·파이썬·필로우·글꼴 버전에서 재현합니다. 다른 렌더링 환경의 바이트 동일성은 보장하지 않습니다.',
                '사람의 의미·가독성 전량 검증과 모델 평가는 수행하지 않았습니다.',
            ],
        )
        with (staging / 'manifest.json').open('x', encoding='utf-8', newline='\n') as handle:
            json.dump(manifest, handle, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            handle.write('\n')
        if output.exists() or output.is_symlink():
            raise FileExistsError(f'Refusing to overwrite {output}')
        staging.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(staging)
        raise


def main(argv=None):
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(description='가상 한국어 업무 자료와 점검 원자료를 생성합니다. 모델 호출은 하지 않습니다.')
    parser.add_argument('--out', required=True, help='아직 존재하지 않는 새 데이터셋 폴더')
    args = parser.parse_args(argv)
    try:
        manifest = generate_dataset(args.out)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(manifest['summary'], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
