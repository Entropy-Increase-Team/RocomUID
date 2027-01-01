import copy
import re
from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from .draw_info_image import draw_rocom_info
from .draw_egg_image import draw_egg_info
from ..utils.error_reply import prefix as P
from ..utils.convert import (
    get_rocom_name, get_pet_info, pet_list, skill_list, UNDISCOVERED_EGG_GROUP,
    normalize_form,
)
from ..rocom_config.rocom_config import RC_CONFIG
from ..utils.rocom_api import wegame_api

async def is_numeric(string):
    try:
        float(string)
        return True
    except ValueError:
        return False

def is_config_enabled(config_key: str) -> bool:
    value = RC_CONFIG.get_config(config_key).data
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {'true', '1', 'yes', 'on', '开启'}

def _get_first_list(data):
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ('items', 'list', 'records', 'results', 'matches', 'pets', 'data'):
        value = data.get(key)
        if isinstance(value, list):
            return value
    for value in data.values():
        if isinstance(value, list):
            return value
    return []

def _extract_egg_item(item):
    if not isinstance(item, dict):
        return None

    pet_info = item.get('pet') or item.get('base_pet') or item.get('pet_info') or item
    if not isinstance(pet_info, dict):
        pet_info = item

    pet_id = (
        pet_info.get('pet_id') or pet_info.get('pet_base_id') or pet_info.get('base_id')
        or pet_info.get('id') or item.get('pet_id') or item.get('pet_base_id')
        or item.get('base_id') or item.get('id')
    )
    name = (
        pet_info.get('name') or pet_info.get('pet_name') or pet_info.get('base_name')
        or item.get('name') or item.get('pet_name') or item.get('base_name')
    )

    if name is None:
        return None

    return str(pet_id or ''), str(name)

def _extract_egg_results(data):
    find_list = []
    seen_names = set()
    for item in _get_first_list(data):
        egg_item = _extract_egg_item(item)
        if egg_item is None:
            continue
        pet_id, name = egg_item
        if name in seen_names:
            continue
        seen_names.add(name)
        find_list.append((pet_id, name))
    return find_list

def _convert_magic_book_skill(item):
    return {
        'id': item.get('skill_id', 0),
        'name': item.get('name', '未知技能'),
        'level': item.get('level', 0),
        'cost': str(item.get('cost', '0')),
        'iconid': item.get('skill_id', 0),
        'icon_url': item.get('icon', ''),
        'power': str(item.get('power', '0')),
        'families': item.get('families') or item.get('element_type', {}).get('name', '无'),
        'desc': item.get('desc', ''),
    }

def _convert_magic_book_pet(data):
    overview = data['overview']
    profile = data['profile']
    family = data['family']
    skills = data['skills']
    pet_id = str(overview['pet_id'])
    local = copy.deepcopy(pet_list.get(pet_id, {}))
    local_evolutions = {
        str(item.get('pet_id')): item
        for item in local.get('evolution_list', [])
    }
    attributes = profile.get('attributes', {})

    local.update({
        'id': overview['pet_id'],
        'name': overview.get('name', local.get('name', '未知精灵')),
        'form': normalize_form(overview.get('form') or local.get('form', '')),
        'icon': local.get('icon', 'JL_dimo'),
        'unit_type': overview.get('type_names') or local.get('unit_type', ['无']),
        'egg_group': overview.get('egg_group_names') or [],
        'description': profile.get('description') or overview.get('description', ''),
        'attribute': {
            'attr_hp': attributes.get('hp', 0),
            'attr_atk': attributes.get('physical_attack', 0),
            'attr_spatk': attributes.get('magic_attack', 0),
            'attr_def': attributes.get('physical_defense', 0),
            'attr_spdef': attributes.get('magic_defense', 0),
            'attr_spd': attributes.get('speed', 0),
        },
        'feature': {
            'id': overview.get('feature', {}).get('skill_id', 200191),
            'name': overview.get('feature', {}).get('name', ''),
            'desc': overview.get('feature', {}).get('desc', ''),
        },
        'evolution_list': [],
        'level_skill_list': [_convert_magic_book_skill(item) for item in skills.get('level', [])],
        'blood_skill_list': [_convert_magic_book_skill(item) for item in skills.get('blood', [])],
        'machine_skill_list': [_convert_magic_book_skill(item) for item in skills.get('machine', [])],
    })

    for member in family.get('members', []):
        member_id = str(member.get('pet_id', ''))
        fallback = local_evolutions.get(member_id, {})
        local['evolution_list'].append({
            'pet_id': member.get('pet_id', 0),
            'name': member.get('name', ''),
            'level': fallback.get('level', member.get('stage', 0)),
            'icon': fallback.get('icon', pet_list.get(member_id, {}).get('icon', 'JL_dimo')),
            'icon_url': member.get('icon', ''),
            'evolution_need': fallback.get('evolution_need', ''),
        })
    if not local['evolution_list']:
        local['evolution_list'] = copy.deepcopy(
            pet_list.get(pet_id, {}).get('evolution_list', [])
        )
    if not local['evolution_list']:
        local_match = next(
            (item for item in pet_list.values()
             if item.get('name') == overview.get('name')),
            None,
        )
        if local_match:
            local['evolution_list'] = copy.deepcopy(
                local_match.get('evolution_list', [])
            )
    if not local['evolution_list']:
        local['evolution_list'] = [{
            'pet_id': overview['pet_id'], 'name': local['name'], 'level': 0,
            'icon': local['icon'], 'evolution_need': '',
        }]
    local['evolution_list'] = local['evolution_list'][:3]
    return local

async def _search_egg_from_local(length: str, weight: str, is_tongcheng_flag: bool):
    find_list = []
    for pet_id, item in pet_list.items():
        if item.get('breeding',None) is None:
            continue
        if item['breeding'].get('random_eggs_group', '') == '':
            continue
        if is_tongcheng_flag and '同乘' not in item.get('talent_random_list',[]):
            continue
        find_flag = 0
        if item['breeding']['height_low'] <= float(length) * 100 and float(length) * 100 <= item['breeding']['height_high']:
            find_flag = find_flag + 1
        if item['breeding']['weight_low'] <= float(weight) * 1000 and float(weight) * 1000 <= item['breeding']['weight_high']:
            find_flag = find_flag + 1
        if find_flag == 2 and item["name"] not in [n for _, n in find_list]:
            find_list.append((pet_id, item["name"]))
    return find_list

sv_rc_rocom_info = SV('rc基础信息查询', priority=5)

@sv_rc_rocom_info.on_command(('精灵蛋', '查蛋'))
async def get_rocom_egg_name(bot: Bot, ev: Event):
    args = ev.text.split()
    if len(args) < 2:
        return await bot.send('请输入需要查询精灵蛋的尺寸与重量', at_sender=True)
    length = args[0]
    if not await is_numeric(length):
        return await bot.send('请输入正确的尺寸信息', at_sender=True)
    weight = args[1]
    if not await is_numeric(weight):
        return await bot.send('请输入正确的重量信息', at_sender=True)
    egg_type = '随机'
    if len(args) == 3:
        egg_type = args[2]
    is_glass_flag = False
    if '炫彩' in egg_type:
        is_glass_flag = True
    is_tongcheng_flag = False
    if '同乘' in egg_type:
        is_tongcheng_flag = True
    if is_config_enabled('RC_egg_predict_api_enable'):
        egg_data = await wegame_api.search_egg(float(length), float(weight))
        if egg_data is None:
            return await bot.send(
                f"精灵蛋预测接口查询失败：{wegame_api.last_error_message or '未知错误'}",
                at_sender=True,
            )
        find_list = _extract_egg_results(egg_data)
        if is_tongcheng_flag:
            find_list = [
                (pet_id, name) for pet_id, name in find_list
                if str(pet_id) in pet_list and '同乘' in pet_list[str(pet_id)].get('talent_random_list', [])
            ]
    else:
        find_list = await _search_egg_from_local(length, weight, is_tongcheng_flag)
    # 渲染样式：图片版（默认，我的出图）/ 文字版，控制台 RC_egg_render_style 可切
    render_style = str(RC_CONFIG.get_config('RC_egg_render_style').data or '图片版')
    if render_style != '文字版':
        im = await draw_egg_info(
            {"length": length, "weight": weight, "egg_type": egg_type}, find_list)
        return await bot.send(im, at_sender=True)
    # 文字版
    names = [n for _, n in find_list]
    if len(names) == 0:
        mes = "暂时没有找到该精灵蛋的匹配信息"
    else:
        mes = f"【查找条件】 \n尺寸：{length}m 重量：{weight}kg\n类型【{egg_type}精灵蛋】\n该精灵蛋有可能出生的精灵为\n"
        shuling = 1
        for rocomname in names:
            mes += f"{rocomname}"
            if shuling == 4:
                shuling = 1
                mes += '\n'
            else:
                shuling = shuling + 1
                if rocomname != names[len(names) - 1]:
                    mes += '、'
        mes += f"\n范围还在更新中，结果仅供参考\n可输入{P}查蛋 [尺寸] [重量] [炫彩/同乘(可选)]查询精灵蛋信息"
    return await bot.send(mes, at_sender=True)

def _egg_group_str(pet) -> str:
    return '、'.join(pet.get('egg_group') or [])


def _cannot_lay_egg(pet) -> bool:
    """蛋组为空或含“未发现”的精灵无法生蛋。"""
    group = pet.get('egg_group') or []
    return (not group) or (UNDISCOVERED_EGG_GROUP in group)


@sv_rc_rocom_info.on_command('配种')
async def get_rocom_egg_info(bot: Bot, ev: Event):
    args = ev.text.split()
    if len(args) < 1:
        return await bot.send('请输入需要查询配种信息的父母精灵名称', at_sender=True)

    if len(args) == 1:
        rocom_id = await get_rocom_name(args[0])
        if rocom_id == 0:
            return await bot.send('精灵名不存在，请输入正确的精灵名称', at_sender=True)
        pet = pet_list[str(rocom_id)]
        if _cannot_lay_egg(pet):
            return await bot.send('精灵无法生蛋哦~', at_sender=True)
        group_str = _egg_group_str(pet)
        return await bot.send(
            f"配种查询结果\n精灵：{pet['name']}\n"
            f"•  {pet['name']}蛋组：{group_str}\n"
            f"可以和以下蛋组的精灵生蛋：{group_str}",
            at_sender=True,
        )

    rocom_id1 = await get_rocom_name(args[0])
    if rocom_id1 == 0:
        return await bot.send('精灵名不存在，请输入正确的精灵名称', at_sender=True)
    rocom_id2 = await get_rocom_name(args[1])
    if rocom_id2 == 0:
        return await bot.send('精灵名不存在，请输入正确的精灵名称', at_sender=True)

    pet1 = pet_list[str(rocom_id1)]
    pet2 = pet_list[str(rocom_id2)]
    group1 = pet1.get('egg_group') or []
    group2 = pet2.get('egg_group') or []

    if _cannot_lay_egg(pet1) or _cannot_lay_egg(pet2):
        return await bot.send('精灵无法生蛋哦~', at_sender=True)

    mes = (
        f"配种查询结果\n父母精灵：{pet1['name']} × {pet2['name']}\n"
        f"•  {pet1['name']}蛋组：{_egg_group_str(pet1)}\n"
        f"•  {pet2['name']}蛋组：{_egg_group_str(pet2)}"
    )
    if any(item in group2 for item in group1):
        return await bot.send(f'{mes}\n双方拥有相同的蛋组，可以进行配种哦~', at_sender=True)
    return await bot.send(f'{mes}\n双方没有相同的蛋组，无法进行配种哦', at_sender=True)

@sv_rc_rocom_info.on_command('技能信息')
async def get_rocom_skill_info(bot: Bot, ev: Event):
    args = ev.text.split()
    if len(args) < 1:
        return await bot.send('请输入需要查询的技能名称', at_sender=True)
    skill_name = args[0]
    if skill_name not in skill_list.keys():
        return await bot.send('技能名不存在，请输入正确的技能名称', at_sender=True)
    
    skill_info = skill_list[skill_name]
    weili = '--' if skill_info[2] == '0' else skill_info[2]
    mes = f"技能名称：{skill_name}\n技能属性：{skill_info[0]}\n技能消耗：{skill_info[1]}cost\n技能威力：{weili}\n技能介绍：{skill_info[3]}"
    await bot.send(mes, at_sender=True)
    
@sv_rc_rocom_info.on_command('图鉴')
async def get_rocom_info_img(bot: Bot, ev: Event):
    args = ev.text.split()
    if len(args) < 1:
        return await bot.send('请输入需要查询的精灵名称', at_sender=True)
    if is_config_enabled('RC_handbook_magic_book_enable'):
        magic_book_data = await wegame_api.get_wiki_pet_by_name(args[0])
        if magic_book_data is None:
            return await bot.send(
                f"魔法书图鉴查询失败：{wegame_api.last_error_message or '未知错误'}",
                at_sender=True,
            )
        pet_info = _convert_magic_book_pet(magic_book_data)
    else:
        pet_id = await get_rocom_name(args[0])
        if pet_id == 0:
            return await bot.send('精灵名称不存在，请输入正确的精灵名称', at_sender=True)
        pet_info = await get_pet_info(pet_id)
    im = await draw_rocom_info(pet_info)
    await bot.send(im, at_sender=True)
    
@sv_rc_rocom_info.on_command('查找精灵')
async def find_rocom_list_info(bot: Bot, ev: Event):
    args = ev.text.split()
    help_msg = '请输入 查找精灵+查找条件[名字/属性/蛋组/特性/技能/种族(生命、物攻、魔攻、物防、魔防、速度[小于/大于])] 不同的筛选条件用空格分开，类型与内容用逗号分开。\n举例：查找精灵 犬\n举例：查找精灵 特性,最好的伙伴 技能,折射,光球 魔攻,大于,60'
    if len(args) < 1:
        return await bot.send(help_msg, at_sender=True)
    find_tj_list = ['名字', '特性', '技能', '生命', '物攻', '物防', '魔攻', '魔防', '速度', '属性', '蛋组']
    zhongzu_index_list = {
        '生命': 'attr_hp',
        '物攻': 'attr_atk',
        '魔攻': 'attr_spatk',
        '物防': 'attr_def',
        '魔防': 'attr_spdef',
        '速度': 'attr_spd'
    }

    find_args = []
    for item in args:
        item = item.replace('，', ',').strip()
        iteminfo = [info.strip() for info in re.split(',', item)]
        if iteminfo[0] == '':
            return await bot.send('查找条件不能为空', at_sender=True)

        if iteminfo[0] not in find_tj_list:
            find_args.append(['名字', item])
            continue

        if iteminfo[0] in ['名字', '特性', '蛋组']:
            if len(iteminfo) < 2 or iteminfo[1] == '':
                return await bot.send(f'请输入{iteminfo[0]}的查询内容', at_sender=True)
        elif iteminfo[0] in ['属性', '技能']:
            if len(iteminfo) < 2 or any(info == '' for info in iteminfo[1:]):
                return await bot.send(f'请输入{iteminfo[0]}的查询内容', at_sender=True)
        elif iteminfo[0] in ['生命', '物攻', '魔攻', '物防', '魔防', '速度']:
            if len(iteminfo) < 3 or iteminfo[1] == '' or iteminfo[2] == '':
                return await bot.send(f'请输入{iteminfo[0]}的比较方式和数值，例如：{iteminfo[0]},大于,60', at_sender=True)
            if iteminfo[1] not in ['大于', '小于']:
                return await bot.send(f'{iteminfo[0]}的比较方式只能为“大于”或“小于”', at_sender=True)
            if not await is_numeric(iteminfo[2]):
                return await bot.send(f'{iteminfo[0]}的比较数值请输入数字', at_sender=True)

        find_args.append(iteminfo)

    rocom_find_list = list(pet_list.keys())
    find_cocom_list = copy.deepcopy(rocom_find_list)

    for iteminfo in find_args:
        if len(rocom_find_list) <= 0:
            break
        if iteminfo[0] == '名字':
            for rocom_id in rocom_find_list:
                if str(iteminfo[1]) not in str(pet_list[rocom_id].get('name', '')):
                    find_cocom_list.remove(rocom_id)
        if iteminfo[0] == '特性':
            for rocom_id in rocom_find_list:
                if str(iteminfo[1]) not in str(pet_list[rocom_id]["feature"].get("name", '')):
                    find_cocom_list.remove(rocom_id)
            # print(find_cocom_list)
        if iteminfo[0] == '蛋组':
            for rocom_id in rocom_find_list:
                if str(iteminfo[1]) not in str(pet_list[rocom_id]["egg_group"]):
                    find_cocom_list.remove(rocom_id)
        if iteminfo[0] == '属性':
            find_shux_list = []
            for shux_item in iteminfo:
                if shux_item != '属性':
                    find_shux_list.append(shux_item)
            for rocom_id in rocom_find_list:
                find_list_info = []
                for shuxing_name in find_shux_list:
                    if shuxing_name in pet_list[rocom_id]['unit_type']:
                        find_list_info.append(shuxing_name)
                if find_shux_list != find_list_info:
                    find_cocom_list.remove(rocom_id)
        if iteminfo[0] in ['生命', '物攻', '魔攻', '物防', '魔防', '速度']:
            for rocom_id in rocom_find_list:
                if iteminfo[1] == '大于':
                    if int(pet_list[rocom_id]["attribute"][zhongzu_index_list[iteminfo[0]]]) < int(iteminfo[2]):
                        find_cocom_list.remove(rocom_id)
                else:
                    if int(pet_list[rocom_id]["attribute"][zhongzu_index_list[iteminfo[0]]]) > int(iteminfo[2]):
                        find_cocom_list.remove(rocom_id)
            # print(find_cocom_list)
        if iteminfo[0] == '技能':
            find_jineng_list = []
            for jineng_item in iteminfo:
                if jineng_item != '技能':
                    find_jineng_list.append(jineng_item)
            # print(find_jineng_list)
            for rocom_id in rocom_find_list:
                find_list_info = []
                for jineng_name in find_jineng_list:
                    level_skills = []
                    if len(pet_list[rocom_id]["level_skill_list"]) > 0:
                        level_skills = [skill["name"] for skill in pet_list[rocom_id]["level_skill_list"]]
                    if jineng_name in level_skills and jineng_name not in find_list_info:
                        find_list_info.append(jineng_name)
                    machine_skills = []
                    if len(pet_list[rocom_id]["machine_skill_list"]) > 0:
                        machine_skills = [skill["name"] for skill in pet_list[rocom_id]["machine_skill_list"]]
                    if jineng_name in machine_skills and jineng_name not in find_list_info:
                        find_list_info.append(jineng_name)
                    blood_skills = []
                    if len(pet_list[rocom_id]["blood_skill_list"]) > 0:
                        blood_skills = [skill["name"] for skill in pet_list[rocom_id]["blood_skill_list"]]
                    if jineng_name in blood_skills and jineng_name not in find_list_info:
                        find_list_info.append(jineng_name)
                if find_jineng_list != find_list_info:
                    find_cocom_list.remove(rocom_id)
            # print(find_cocom_list)
        rocom_find_list = copy.deepcopy(find_cocom_list)
    if len(find_cocom_list) > 0:
        find_name_list = []
        for rocom_id in find_cocom_list:
            if pet_list[rocom_id]['name'] not in find_name_list:
                find_name_list.append(pet_list[rocom_id]['name'])

        mes = f"一共查找到{len(find_name_list)}只符合条件的精灵\n具体信息请输入rc图鉴【精灵名】查询\n"
        if len(find_name_list) > 100:
            mes += "超过700只了，这不是到处都是吗"
        else:
            shuling = 1
            for index, rocom_name in enumerate(find_name_list):
                mes += f"{rocom_name}"
                if shuling == 4:
                    shuling = 1
                    mes += '\n'
                else:
                    shuling = shuling + 1
                    if index != len(find_name_list) - 1:
                        mes += '、'
    else:
        mes = '没有查找到符合您输入条件的精灵'
    await bot.send(mes)
