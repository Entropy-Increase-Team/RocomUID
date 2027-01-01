import math
import time
from pathlib import Path

import pytz
from datetime import datetime
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from gsuid_core.utils.image.convert import convert_img
from gsuid_core.utils.image.image_tools import get_pic

from ..rocom_config.rocom_config import RC_CONFIG
from ..utils.fonts.rocom_fonts import rc_font_40, skill_font_18, skill_font_26
from ..utils.image.image_tools import get_footer_w, FOOTER

TEXT_PATH = Path(__file__).parent / 'texture2D'

# 远行商人样式素材
title = Image.open(TEXT_PATH / 'title.png').convert('RGBA')
num_badge = Image.open(TEXT_PATH / 'num_badge.png').convert('RGBA')
footer_frame = Image.open(TEXT_PATH / 'footer_frame.png').convert('RGBA')
hot_badge = Image.open(TEXT_PATH / 'hot.png').convert('RGBA')
coin_icon = Image.open(TEXT_PATH / 'coin.png').convert('RGBA')

# 远行商人样式素材
classic_badge = Image.open(TEXT_PATH / 'badge.png').convert('RGBA')
classic_banner = Image.open(TEXT_PATH / 'banner.png').convert('RGBA')
classic_susume = Image.open(TEXT_PATH / 'susume.png').convert('RGBA')
classic_footer = get_footer_w(FOOTER)
classic_top_img = Image.open(TEXT_PATH / 'bg_top.jpg').convert('RGB')
classic_footer_img = Image.open(TEXT_PATH / 'bg_footer.jpg').convert('RGB')

PRODUCT_FONT_PATH = TEXT_PATH / 'product.ttf'
NUMBER_FONT_PATH = TEXT_PATH / 'number.woff2'


def product_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(PRODUCT_FONT_PATH), size=size)


def number_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(NUMBER_FONT_PATH), size=size)


font_name = product_font(150)
font_empty = product_font(64)
font_date = product_font(32)
font_time = product_font(50)
font_num = number_font(28)
font_price = number_font(136)
font_unit = number_font(58)
font_limit = number_font(36)

PAGE_WIDTH = 1080
PAGE_BG = (244, 238, 224, 255)
DARK = (63, 56, 50, 255)
CREAM = (244, 238, 224, 255)
CARD_BG = (206, 200, 188, 255)
GRAY = (131, 127, 118, 255)
LIMIT_BG = (135, 128, 112, 255)
LIMIT_TEXT = (253, 247, 233, 255)

CARD_TEXT_LEFT_X = 210
CARD_PRICE_CENTER_Y = 162

ROUND_WINDOWS = [
    {'id': 1, 'label': '08:00-11:59', 'start': 8, 'end': 12},
    {'id': 2, 'label': '12:00-15:59', 'start': 12, 'end': 16},
    {'id': 3, 'label': '16:00-19:59', 'start': 16, 'end': 20},
    {'id': 4, 'label': '20:00-23:59', 'start': 20, 'end': 24},
]

CLASSIC_ROUND_WINDOWS = [
    ['1', 8, 11],
    ['2', 12, 15],
    ['3', 16, 19],
    ['4', 20, 23],
]

# 商品售卖时段
ALL_DAY_TITLE = '全天在售'
ALL_DAY_PERIOD_TEXT = '08:00 ~ 24:00'
ALL_DAY_TIME_COLOR = (255, 186, 92, 255)
ALL_DAY_BAR_BG = (163, 122, 52, 255)

_ALL_DAY_START_CLOCK = '08:00'
_ALL_DAY_END_CLOCKS = ('00:00', '24:00', '23:59')


def _clock_text(value) -> str:
    text = str(value or '').strip()
    return text.split()[-1] if text else ''


def is_all_day_product(product) -> bool:
    """这件商品是不是「全天在售」。"""
    if not isinstance(product, dict):
        return False
    return (
        _clock_text(product.get('starttime')) == _ALL_DAY_START_CLOCK
        and _clock_text(product.get('endtime')) in _ALL_DAY_END_CLOCKS
    )


def _round_key_order(round_key) -> int:
    try:
        return int(round_key)
    except (TypeError, ValueError):
        return 99


def collect_all_day_products(rounds) -> list:
    if not isinstance(rounds, dict):
        return []

    collected = []
    seen = set()
    for round_key in sorted(rounds.keys(), key=_round_key_order):
        round_data = rounds.get(round_key) or {}
        products = round_data.get('products') if isinstance(round_data, dict) else None
        if not isinstance(products, list):
            continue
        for product in products:
            if not is_all_day_product(product):
                continue
            name = str(product.get('name') or product.get('goods_id') or '')
            if name in seen:
                continue
            seen.add(name)
            collected.append(product)
    return collected


def _fit_font(text: str, base_size: int, max_width: int) -> ImageFont.FreeTypeFont:
    size = base_size
    while size >= 72:
        font = product_font(size)
        bbox = ImageDraw.Draw(Image.new('RGBA', (1, 1))).textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size -= 6
    return product_font(size)


def _paste_with_outline(
    base: Image.Image,
    img: Image.Image,
    pos: tuple[int, int],
    outline: int = 11,
    outline_color: tuple[int, int, int, int] = CREAM,
    offset: tuple[int, int] = (3, 3),
) -> None:
    source = img.convert('RGBA')
    pad = outline + max(abs(offset[0]), abs(offset[1])) + 4

    padded = Image.new('RGBA', (source.width + pad * 2, source.height + pad * 2), (0, 0, 0, 0))
    padded.paste(source, (pad, pad), source)

    alpha = padded.getchannel('A')
    outline_alpha = alpha.filter(ImageFilter.MaxFilter(outline * 2 + 1))
    outline_img = Image.new('RGBA', padded.size, outline_color)
    outline_img.putalpha(outline_alpha)

    layer = Image.new('RGBA', padded.size, (0, 0, 0, 0))
    layer.paste(outline_img, offset, outline_img)
    layer.paste(padded, (0, 0), padded)

    base.paste(layer, (pos[0] - pad, pos[1] - pad), layer)


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    stroke_width: int = 0,
    stroke_fill: tuple[int, int, int, int] = CREAM,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    x = center[0] - (bbox[2] - bbox[0]) / 2 - bbox[0]
    y = center[1] - (bbox[3] - bbox[1]) / 2 - bbox[1]
    draw.text((x, y), text, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)


def _draw_gradient_text(
    base: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    top_color: tuple[int, int, int] = (208, 115, 56),
    bottom_color: tuple[int, int, int] = (221, 144, 54),
    stroke_width: int = 0,
    stroke_fill: tuple[int, int, int, int] = CREAM,
    scale_x: float = 1.0,
    tracking: int = 0,
) -> int:
    if not text:
        text = '0'

    text = str(text)
    tmp = Image.new('RGBA', (1, 1), (0, 0, 0, 0))
    tmp_draw = ImageDraw.Draw(tmp)

    char_boxes = [tmp_draw.textbbox((0, 0), ch, font=font, stroke_width=stroke_width) for ch in text]
    min_y = min(box[1] for box in char_boxes)
    max_y = max(box[3] for box in char_boxes)
    advances = [font.getlength(ch) for ch in text]
    width = math.ceil(sum(advances) + tracking * max(0, len(text) - 1))
    height = math.ceil(max_y - min_y)

    text_layer = Image.new('RGBA', (width + 40, height + 40), (0, 0, 0, 0))
    text_draw = ImageDraw.Draw(text_layer)
    mask = Image.new('L', text_layer.size, 0)
    mask_draw = ImageDraw.Draw(mask)

    cursor_x = 20
    base_y = 20 - min_y

    for index, ch in enumerate(text):
        if stroke_width > 0:
            text_draw.text(
                (cursor_x, base_y),
                ch,
                font=font,
                fill=(0, 0, 0, 0),
                stroke_width=stroke_width,
                stroke_fill=stroke_fill,
            )
        mask_draw.text((cursor_x, base_y), ch, font=font, fill=255)
        cursor_x += advances[index] + tracking

    gradient = Image.new('RGBA', text_layer.size, (0, 0, 0, 0))
    grad_px = gradient.load()
    for y in range(text_layer.height):
        ratio = y / max(1, text_layer.height - 1)
        r = int(top_color[0] * (1 - ratio) + bottom_color[0] * ratio)
        g = int(top_color[1] * (1 - ratio) + bottom_color[1] * ratio)
        b = int(top_color[2] * (1 - ratio) + bottom_color[2] * ratio)
        for x in range(text_layer.width):
            grad_px[x, y] = (r, g, b, 255)
    text_layer.alpha_composite(Image.composite(gradient, Image.new('RGBA', text_layer.size, (0, 0, 0, 0)), mask))

    if scale_x != 1.0:
        scaled_width = max(1, int(text_layer.width * scale_x))
        text_layer = text_layer.resize((scaled_width, text_layer.height), Image.Resampling.LANCZOS)
        width = max(1, int(width * scale_x))

    base.paste(text_layer, (int(pos[0] - 20), int(pos[1] - 20)), text_layer)
    return width


def _get_current_round_info() -> tuple[str, str]:
    now = datetime.now(pytz.timezone('Asia/Shanghai'))
    date_str = f'{now.month}.{now.day}'
    time_range = '--:--~--:--'
    for win in ROUND_WINDOWS:
        if win['start'] <= now.hour < win['end']:
            time_range = win['label']
            break
    return date_str, time_range


def _extract_price(item: dict) -> str:
    """取商品单价文本"""
    raw = item.get('price')
    if raw is None or raw == '':
        raw = item.get('cost')

    if isinstance(raw, dict):
        for key in ('real', 'origin'):
            node = raw.get(key)
            amount = node.get('amount') if isinstance(node, dict) else node
            if amount is None or amount == '':
                continue
            try:
                return str(int(amount))
            except (TypeError, ValueError):
                continue
        return '0'

    if raw is None or raw == '':
        return '0'
    try:
        return str(int(raw))
    except (TypeError, ValueError):
        return str(raw)


def _price_or_none(item: dict):
    """取可用单价文本。"""
    price = _extract_price(item)
    if not price or price == '0':
        return None
    return price


def _build_price_row(
    item: dict,
    price_size: int = 38,
    coin_size: int = 26,
    max_width: int = 250,
    unit_fill: tuple[int, int, int] = (198, 222, 246),
    unit_stroke: tuple[int, int, int] = (22, 58, 92),
) -> Image.Image | None:
    price = _price_or_none(item)
    if not price:
        return None

    coin_gap = 6
    tuck = int(price_size * 0.3)
    unit_gap = int(price_size * 0.42)
    unit_size = max(18, round(price_size * 0.45))
    price_font = number_font(price_size)
    unit_font = number_font(unit_size)

    def _group_width() -> float:
        price_w = price_font.getlength(price) - 3 * (len(price) - 1)
        return coin_size + coin_gap + price_w - tuck + unit_gap + unit_font.getlength('个')

    while price_size > 22 and _group_width() > max_width:
        price_size -= 2
        tuck = int(price_size * 0.3)
        unit_gap = int(price_size * 0.42)
        unit_size = max(18, round(price_size * 0.45))
        price_font = number_font(price_size)
        unit_font = number_font(unit_size)

    layer = Image.new('RGBA', (max_width + 120, price_size * 3 + 60), (0, 0, 0, 0))
    layer_draw = ImageDraw.Draw(layer)
    coin_x = 40
    price_x = coin_x + coin_size + coin_gap
    price_w = _draw_gradient_text(
        layer,
        (price_x, price_size),
        price,
        price_font,
        stroke_width=3,
        tracking=-3,
    )
    ink = layer.split()[-1].point(lambda v: 255 if v > 8 else 0).getbbox()
    price_y = (ink[1] + ink[3]) // 2  # 数字墨迹中心，金币和 /个 都挂它

    coin = coin_icon.resize((coin_size, coin_size), Image.Resampling.LANCZOS)
    _paste_with_outline(layer, coin, (coin_x, price_y - coin_size // 2), outline=3, offset=(0, 0))

    slash_x = price_x + price_w - tuck
    layer_draw.text(
        (slash_x, price_y - int(price_size * 0.4)),
        '/',
        font=price_font,
        fill=unit_fill,
        stroke_width=2,
        stroke_fill=unit_stroke,
    )
    layer_draw.text(
        (slash_x + unit_gap, price_y),
        '个',
        font=unit_font,
        fill=unit_fill,
        stroke_width=2,
        stroke_fill=unit_stroke,
    )

    ink = layer.split()[-1].point(lambda v: 255 if v > 8 else 0).getbbox()
    return layer.crop(ink)


def _is_hot_item(item: dict) -> bool:
    if 'isHot' in item:
        return bool(item.get('isHot'))
    return item.get('name') in ['炫彩精灵蛋', '棱镜球', '国王球']


async def _draw_goods_card(img: Image.Image, item: dict, index: int, top: int) -> None:
    card = Image.new('RGBA', (1043, 308), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    is_ended = bool(item.get('isEnded', False))
    card_alpha = 128 if is_ended else 255
    name_color = (135, 128, 112, card_alpha) if is_ended else DARK
    shadow_color = (200, 194, 184, card_alpha) if is_ended else CREAM
    price_gray = (135, 128, 112, card_alpha) if is_ended else GRAY

    draw.rounded_rectangle((0, 0, 1043, 308), radius=15, fill=(*CARD_BG[:3], card_alpha))

    # 商品名
    name = str(item.get('goods_name') or item.get('name') or '未知商品')
    name_font = _fit_font(name, 150, 735)
    bbox = draw.textbbox((0, 0), name, font=name_font)
    name_x = 378 - (bbox[2] - bbox[0]) / 2 - bbox[0]
    name_y = -8 - bbox[1]
    draw.text((name_x + 2, name_y + 4), name, font=name_font, fill=shadow_color, stroke_width=11, stroke_fill=shadow_color)
    draw.text((name_x, name_y), name, font=name_font, fill=name_color)

    # 编号角标
    num = str(item.get('num') or f'{index + 1:02d}')
    card.paste(num_badge, (725, -15), num_badge)
    _draw_centered_text(draw, (762, 12), num, font_num, LIMIT_TEXT)

    # 商品图标
    icon_url = item.get('iconUrl') or item.get('image')
    if icon_url:
        try:
            prop_icon = await get_pic(icon_url)
            prop_icon = prop_icon.convert('RGBA')
            prop_icon = prop_icon.resize((260, 260), Image.Resampling.LANCZOS)
            icon_x = 725 + (260 - prop_icon.width) // 2
            icon_y = 31 + (260 - prop_icon.height) // 2
            _paste_with_outline(card, prop_icon, (icon_x, icon_y), outline=11)
        except Exception:
            pass

    if _is_hot_item(item):
        hot = hot_badge.resize((111, 111), Image.Resampling.LANCZOS)
        card.paste(hot, (910, 0), hot)

    # 价格区域：金币 + 数字 + /个
    coin = coin_icon.resize((91, 90), Image.Resampling.LANCZOS)
    _paste_with_outline(card, coin, (171, 141), outline=8, offset=(0, 0))
    price = _extract_price(item)

    price_x = 260
    price_y = 135
    if is_ended:
        price_w = _draw_gradient_text(
            card,
            (price_x, price_y),
            price,
            font_price,
            top_color=price_gray[:3],
            bottom_color=price_gray[:3],
            stroke_width=11,
            scale_x=1.08,
            tracking=-14,
        )
    else:
        price_w = _draw_gradient_text(
            card,
            (price_x, price_y),
            price,
            font_price,
            stroke_width=11,
            scale_x=1.08,
            tracking=-14,
        )

    sep_x = price_x + price_w - 50
    sep_y = price_y - 1
    draw.text((sep_x + 2, sep_y + 4), '/', font=font_price, fill=CREAM, stroke_width=11, stroke_fill=CREAM)
    draw.text((sep_x, sep_y), '/', font=font_price, fill=price_gray)
    unit_x = sep_x + 58
    unit_y = price_y + 63
    draw.text((unit_x + 2, unit_y + 4), '个', font=font_unit, fill=CREAM, stroke_width=8, stroke_fill=CREAM)
    draw.text((unit_x, unit_y), '个', font=font_unit, fill=price_gray)

    # 限购信息：全天在售的商品单列一条「全天在售」
    is_all_day = is_all_day_product(item)
    buy_limit = item.get('buy_limit_num') or item.get('limit_num') or item.get('limitNum')
    if is_all_day:
        remaining = f'{ALL_DAY_TITLE} 限购{buy_limit}个' if buy_limit else ALL_DAY_TITLE
    else:
        remaining = str(item.get('remainingStr') or item.get('limit') or '')
        if not remaining:
            if buy_limit:
                remaining = f'本轮限购{buy_limit}个'
            else:
                remaining = f"{item.get('starttime', '')} {item.get('endtime', '')}".strip() or '本轮限购--个'

    limit_bbox = draw.textbbox((0, 0), remaining, font=font_limit)
    limit_w = max(393, limit_bbox[2] - limit_bbox[0] + 60)
    limit_x = 377 - limit_w // 2
    draw.rounded_rectangle((limit_x, 243, limit_x + limit_w, 297), radius=14, fill=CREAM)
    draw.rounded_rectangle(
        (limit_x + 8, 251, limit_x + limit_w - 8, 289),
        radius=10,
        fill=ALL_DAY_BAR_BG if is_all_day else LIMIT_BG,
    )
    _draw_centered_text(draw, (377, 270), remaining, font_limit, LIMIT_TEXT)

    if is_ended:
        alpha = card.getchannel('A').point(lambda a: int(a * 0.5))
        card.putalpha(alpha)

    img.paste(card, (20, top), card)


async def _draw_merchant_info_new(merchant_info):
    goods_count = len(merchant_info)
    start_y = 592
    card_height = 308
    gap = 43

    last_card_top = start_y + max(goods_count - 1, 0) * (card_height + gap)
    bottom_frame_top = last_card_top + 287
    img_height = bottom_frame_top + 160

    img = Image.new('RGBA', (PAGE_WIDTH, img_height), PAGE_BG)
    draw = ImageDraw.Draw(img)

    # 顶部标题图与时间
    img.paste(title, (20, 21), title)
    date_str, time_range = _get_current_round_info()
    draw.text((342, 446), date_str, font=font_date, fill=(129, 120, 115, 255), stroke_width=10, stroke_fill=DARK)
    draw.text((468, 432), time_range, font=font_time, fill=(240, 201, 70, 255), stroke_width=10, stroke_fill=DARK)

    if merchant_info:
        for index, item in enumerate(merchant_info):
            await _draw_goods_card(img, item, index, start_y + index * (card_height + gap))
    else:
        draw.rounded_rectangle((20, start_y, 1063, start_y + card_height), radius=15, fill=CARD_BG)
        _draw_centered_text(draw, (541, start_y + 154), '暂无商品', font_empty, LIMIT_BG)

    img.paste(footer_frame, (0, bottom_frame_top), footer_frame)

    res = await convert_img(img)
    return res


def _get_classic_round_info(prop_num: int) -> tuple[str, str, str]:
    now = datetime.now(pytz.timezone('Asia/Shanghai'))
    this_hour = now.hour
    this_minute = now.minute

    round_id = '1'
    round_index = 0
    for index, item in enumerate(CLASSIC_ROUND_WINDOWS):
        if item[1] <= this_hour <= item[2]:
            round_id = item[0]
            round_index = index
            break

    last_hour = CLASSIC_ROUND_WINDOWS[round_index][2] - this_hour
    last_min = 59 - this_minute
    last_time = ''
    if last_hour > 0:
        last_time += f'{last_hour}时'
    if last_min > 0:
        last_time += f'{last_min}分'
    if not last_time:
        last_time = '即将刷新'

    return f'当前商品 {prop_num}', f'第 {round_id}/4 轮', f'剩余 {last_time}'


async def _draw_merchant_info_classic(merchant_info):
    prop_num = len(merchant_info)
    prop_height = max(556, math.ceil(prop_num / 2) * 206)
    img_height = prop_height + 474

    img = Image.new('RGBA', (1000, img_height))
    img.paste(classic_top_img, (0, 0))

    bg_center = Image.open(TEXT_PATH / 'bg_center.jpg').resize((1000, prop_height))
    img.paste(bg_center, (0, 321))
    img.paste(classic_footer_img, (0, prop_height + 321))
    img.paste(classic_banner, (196, 252), classic_banner)

    img_draw = ImageDraw.Draw(img)
    prop_num_text, round_text, last_time_text = _get_classic_round_info(prop_num)

    img_draw.text((285, 270), prop_num_text, (255, 255, 255), skill_font_26, 'mm')
    img_draw.text((500, 270), round_text, (255, 255, 255), skill_font_26, 'mm')
    img_draw.text((706, 270), last_time_text, (255, 255, 255), skill_font_26, 'mm')

    start_height = 277
    for index, prop_item in enumerate(merchant_info):
        rc_y = math.floor(index / 2)
        rc_x = index - (2 * rc_y)

        prop_img = Image.new('RGBA', (512, 256), (255, 255, 255, 0))
        prop_img.paste(classic_badge, (0, 0), classic_badge)

        icon_url = prop_item.get('image') or prop_item.get('iconUrl')
        if icon_url:
            try:
                prop_icon = await get_pic(icon_url)
                prop_icon = prop_icon.convert('RGBA')
                width, height = prop_icon.size
                if width >= height:
                    scale = 145 / width
                    width = 145
                    height = int(height * scale)
                else:
                    scale = 145 / height
                    width = int(width * scale)
                    height = 145
                prop_icon = prop_icon.resize((width, height), Image.Resampling.LANCZOS)
                icon_x = 131 - int(width / 2)
                icon_y = 128 - int(height / 2)
                prop_img.paste(prop_icon, (icon_x, icon_y), prop_icon)
            except Exception:
                pass

        prop_draw = ImageDraw.Draw(prop_img)
        name = str(prop_item.get('name') or prop_item.get('goods_name') or '未知商品')
        price_row = _build_price_row(prop_item)
        name_y, time_y = (94, 130) if price_row is not None else (114, 150)
        prop_draw.text((CARD_TEXT_LEFT_X, name_y), name, (255, 255, 63), rc_font_40, 'lm')

        start_time = prop_item.get('starttime', '')
        end_time = prop_item.get('endtime', '')
        prop_time = f'{start_time} ~ {end_time}'
        prop_time_color = (198, 222, 246)
        if is_all_day_product(prop_item):
            prop_time = f'{ALL_DAY_TITLE} {ALL_DAY_PERIOD_TEXT}'
            prop_time_color = ALL_DAY_TIME_COLOR
        prop_draw.text((CARD_TEXT_LEFT_X, time_y), prop_time, prop_time_color, skill_font_18, 'lm')

        if price_row is not None:
            prop_img.alpha_composite(
                price_row,
                (CARD_TEXT_LEFT_X - 7, CARD_PRICE_CENTER_Y - price_row.height // 2),
            )

        if name in ['炫彩精灵蛋', '棱镜球', '国王球']:
            prop_img.paste(classic_susume, (371, 37), classic_susume)

        img.paste(prop_img, (453 * rc_x + 14, rc_y * 206 + start_height), prop_img)

    img.paste(classic_footer, (277, img_height - 95), classic_footer)
    res = await convert_img(img)
    return res


TODAY_GOOD_NAMES = ('炫彩精灵蛋', '棱镜球', '国王球', '祝福项坠')
TODAY_COLUMNS = 6
TODAY_CELL_W = 170
TODAY_CELL_H = 214
TODAY_ROW_GAP = 26
TODAY_HEADER_H = 58
TODAY_ROUND_GAP = 28
TODAY_RED = (196, 62, 54, 255)
TODAY_ALL_DAY_BG = (232, 223, 200, 255)


def _today_round_period(round_index: int) -> str:
    for win in ROUND_WINDOWS:
        if win['id'] == round_index:
            return win['label']
    return '时间未知'


def _today_cell_font(text: str) -> ImageFont.FreeTypeFont:
    size = 40
    while size >= 20:
        font = product_font(size)
        bbox = ImageDraw.Draw(Image.new('RGBA', (1, 1))).textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= TODAY_CELL_W - 16:
            return font
        size -= 3
    return product_font(20)


async def _draw_today_goods_cell(
    base: Image.Image,
    product: dict,
    x: int,
    y: int,
) -> None:
    cell = Image.new('RGBA', (TODAY_CELL_W, TODAY_CELL_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(cell)
    draw.rounded_rectangle(
        (0, 0, TODAY_CELL_W, TODAY_CELL_H), radius=14, fill=CARD_BG
    )

    name = str(product.get('name') or '未知商品')
    is_good = any(good in name for good in TODAY_GOOD_NAMES)

    icon_url = product.get('image') or product.get('iconUrl')
    if icon_url:
        try:
            icon = await get_pic(icon_url)
            icon = icon.convert('RGBA')
            icon.thumbnail((120, 120), Image.Resampling.LANCZOS)
            icon_x = (TODAY_CELL_W - icon.width) // 2
            icon_y = 20 + (120 - icon.height) // 2
            _paste_with_outline(cell, icon, (icon_x, icon_y), outline=9)
        except Exception:
            pass

    name_font = _today_cell_font(name)
    name_color = TODAY_RED if is_good else DARK
    bbox = draw.textbbox((0, 0), name, font=name_font)
    name_x = TODAY_CELL_W / 2 - (bbox[2] - bbox[0]) / 2 - bbox[0]
    name_y = 156 - bbox[1]
    draw.text((name_x + 2, name_y + 3), name, font=name_font, fill=CREAM, stroke_width=8, stroke_fill=CREAM)
    draw.text((name_x, name_y), name, font=name_font, fill=name_color)

    if is_good:
        hot = hot_badge.resize((46, 46), Image.Resampling.LANCZOS)
        cell.paste(hot, (TODAY_CELL_W - 52, 4), hot)

    base.paste(cell, (x, y), cell)


def _build_today_block(
    title: str,
    period: str,
    products: list,
    empty_text: str = '待更新',
    is_all_day_block: bool = False,
) -> dict:
    rows = max(1, math.ceil(len(products) / TODAY_COLUMNS)) if products else 1
    height = TODAY_HEADER_H + 16 + rows * TODAY_CELL_H + (rows - 1) * 12
    return {
        'title': title,
        'period': period,
        'products': products,
        'empty_text': empty_text,
        'is_all_day': is_all_day_block,
        'height': height,
    }


async def draw_today_merchant_info(rounds: dict):
    """渲染「今日远行商人」：全天在售 + 四轮汇总成一张图。"""
    round_count = len(ROUND_WINDOWS)
    content_top = 592
    blocks = []

    all_day_products = collect_all_day_products(rounds)
    if all_day_products:
        blocks.append(
            _build_today_block(
                ALL_DAY_TITLE,
                ALL_DAY_PERIOD_TEXT,
                all_day_products,
                is_all_day_block=True,
            )
        )

    for round_index in range(1, round_count + 1):
        round_data = rounds.get(str(round_index)) or {}
        raw_products = [
            item
            for item in (round_data.get('products') or [])
            if isinstance(item, dict)
        ]
        blocks.append(
            _build_today_block(
                f'第{round_index}轮',
                _today_round_period(round_index),
                [item for item in raw_products if not is_all_day_product(item)],
                empty_text='仅全天商品在售' if raw_products else '待更新',
            )
        )

    total_height = sum(block['height'] + TODAY_ROUND_GAP for block in blocks)
    bottom_frame_top = content_top + total_height
    img_height = bottom_frame_top + 160

    img = Image.new('RGBA', (PAGE_WIDTH, img_height), PAGE_BG)
    draw = ImageDraw.Draw(img)

    img.paste(title, (20, 21), title)
    now = datetime.now(pytz.timezone('Asia/Shanghai'))
    date_str = f'{now.month}.{now.day}'
    draw.text((342, 446), date_str, font=font_date, fill=(129, 120, 115, 255), stroke_width=10, stroke_fill=DARK)
    draw.text((468, 432), '今日四轮汇总', font=font_time, fill=(240, 201, 70, 255), stroke_width=10, stroke_fill=DARK)

    cursor_y = content_top
    for block in blocks:
        height = block['height']
        is_all_day_block = block['is_all_day']
        draw.rounded_rectangle(
            (20, cursor_y, 1063, cursor_y + height),
            radius=15,
            fill=TODAY_ALL_DAY_BG if is_all_day_block else (218, 212, 199, 255),
        )

        draw.text(
            (44, cursor_y + 14),
            block['title'],
            font=font_limit,
            fill=TODAY_RED if is_all_day_block else DARK,
        )
        time_label = block['period']
        time_bbox = draw.textbbox((0, 0), time_label, font=font_limit)
        draw.text(
            (1019 - (time_bbox[2] - time_bbox[0]), cursor_y + 14),
            time_label,
            font=font_limit,
            fill=(94, 90, 84, 255),
        )

        products = block['products']
        if products:
            for index, product in enumerate(products):
                row = index // TODAY_COLUMNS
                col = index % TODAY_COLUMNS
                cell_x = 36 + col * (TODAY_CELL_W + 12)
                cell_y = cursor_y + TODAY_HEADER_H + 16 + row * (TODAY_CELL_H + 12)
                await _draw_today_goods_cell(img, product, cell_x, cell_y)
        else:
            _draw_centered_text(
                draw,
                (541, cursor_y + TODAY_HEADER_H + 16 + TODAY_CELL_H // 2),
                block['empty_text'],
                font_empty,
                GRAY,
            )

        cursor_y += height + TODAY_ROUND_GAP

    img.paste(footer_frame, (0, bottom_frame_top), footer_frame)
    return await convert_img(img)


def _normalize_merchant_render_style(style: str) -> str:
    style = str(style or '').strip().lower()
    if style in {'简约', 'classic'}:
        return 'classic'
    if style in {'大字版', 'new'}:
        return 'new'
    if style in {'远区商人', 'axin', '阿信识区'}:
        return 'axin'
    return style or 'new'


async def draw_merchant_info(merchant_info):
    style = _normalize_merchant_render_style(RC_CONFIG.get_config('RC_merchant_render_style').data)
    if style == 'classic':
        return await _draw_merchant_info_classic(merchant_info)
    if style == 'axin':
        from .axin_style import draw_merchant_info_axin

        return await draw_merchant_info_axin(merchant_info)
    return await _draw_merchant_info_new(merchant_info)
