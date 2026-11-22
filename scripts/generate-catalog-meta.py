"""Generate src/catalog-meta.json with localized School, Club, and Tag metadata
for all installed characters, sourced from official students-wave16-cn.json.
"""
import json, pathlib

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'

SCHOOL_LABELS = {
    'Abydos': '阿拜多斯',
    'Gehenna': '格黑娜',
    'Trinity': '崔尼蒂',
    'Millennium': '千年科技',
    'Hyakkiyako': '百鬼夜行',
    'Shanhaijing': '山海经',
    'RedWinter': '赤冬联邦',
    'Valkyrie': '瓦尔基里',
    'SRT': 'SRT特种学园',
    'Arius': '阿里乌斯',
    'Highlander': '海兰德铁道',
    'WildHunt': '狂猎艺术',
    'Odyssey': '奥德赛海洋',
    'Tokiwadai': '常盘台中学',
    'Sakugawa': '栅川中学',
    'ETC': '联邦学生会 / 其他',
}

CLUB_LABELS = {
    'AbydosStudentCouncil': '阿拜多斯学生会',
    'Countermeasure': '对策委员会',
    'AriusSqud': '阿里乌斯小队',
    'NicomediasTroop': '尼科米底亚小队',
    'BlackTortoisePromenade': '玄武商会',
    'Genryumon': '玄龙门',
    'Meihuayuan': '梅花园',
    'Endanbou': '炼丹研究会',
    'BookClub': '图书委员会',
    'HoukagoDessert': '放学后甜点部',
    'Justice': '正义实现委员会',
    'KnightsHospitaller': '救护骑士团',
    'RemedialClass': '补习部',
    'SisterHood': '修女会',
    'TeaParty': '茶话会',
    'TrinityVigilance': '崔尼蒂自警团',
    'CentralControlCenter': '中央管制中心',
    'FreightLogisticsDepartment': '货物运输管理部',
    'Class183': '183号特别班',
    'Class227': '227号特别班',
    'KnowledgeLiberationFront': '知识解放战线',
    'LaborParty': '工务部',
    'PublishingDepartment': '出版部',
    'RedwinterSecretary': '赤冬事务局',
    'CleanNClearing': 'C&C',
    'Engineer': '工程部',
    'GameDev': '游戏开发部',
    'SPTF': '超现象特务部',
    'TheSeminar': '研讨会',
    'TrainingClub': '训练部',
    'Veritas': '贝里塔斯',
    'Emergentology': '急救医学部',
    'FoodService': '供给部',
    'Fuuki': '风纪委员会',
    'GourmetClub': '美食研究会',
    'HotSpringsDepartment': '温泉开发部',
    'Kohshinjo68': '便利屋68',
    'PandemoniumSociety': '万魔殿',
    'ShinySparkleSociety': '闪亮部',
    'DivingClub': '潜水部',
    'FoxSquad': 'FOX小队',
    'RabbitPlatoon': 'RABBIT小队',
    'FreeTradeCartel': '自由贸易卡特尔',
    'OccultClub': '超自然研究会',
    'Hyakkayouran': '百花缭乱纷争调停委员会',
    'MatsuriOffice': '祭典运营管理部',
    'NinpoKenkyubu': '忍术研究部',
    'Onmyobu': '阴阳部',
    'Shugyobu': '修行部',
    'PublicPeaceBureau': '公安局',
    'anzenkyoku': '生活安全局',
    'EmptyClub': '无所属 / 其他',
}

OVERRIDES = {
    'np0283': ('SRT', 'FoxSquad'),
    'yukino': ('SRT', 'FoxSquad'),
    'plana': ('ETC', 'EmptyClub'),
    'arona': ('ETC', 'EmptyClub'),
    'kei_story': ('Millennium', 'GameDev'),
    'kei_combat_story': ('Millennium', 'GameDev'),
    'rio_battle': ('Millennium', 'TheSeminar'),
    'toki_battle': ('Millennium', 'CleanNClearing'),
    'toki_armor': ('Millennium', 'CleanNClearing'),
    'toki_combat': ('Millennium', 'CleanNClearing'),
}

STYLE_RULES = [
    ('泳装', ['泳装']),
    ('礼服', ['礼服']),
    ('新年', ['新年', '正月']),
    ('女仆', ['女仆']),
    ('兔女郎', ['兔女郎']),
    ('运动服', ['体操服', '运动服', '应援团']),
    ('制服', ['制服']),
    ('偶像', ['偶像']),
    ('睡衣', ['睡衣']),
    ('温泉', ['温泉']),
    ('旗袍', ['旗袍']),
    ('临战 / 武装', ['临战', '武装', '战斗', '装甲', 'Terror', '骑行']),
    ('圣诞', ['圣诞']),
    ('乐队', ['乐队']),
    ('魔法少女', ['魔法少女']),
    ('赛车服', ['赛车服']),
    ('私服 / 便服', ['便服', '私服', '导游', '露营', '打工', '白色外套']),
    ('剧情 / 特殊', ['剧情', '探索', 'NPC', '幼女', '旧版']),
]


def infer_tags(cid, manifest):
    name = manifest.get('name', '')
    tags = []
    suffix = name.split('·', 1)[1].strip() if '·' in name else ''
    matched_style = False
    for label, kws in STYLE_RULES:
        if any(k in suffix or k in name for k in kws):
            tags.append(label)
            matched_style = True
            break
    if not matched_style:
        tags.append('原版')

    furn = manifest.get('furniture', [])
    if furn:
        tags.append('有家具')
        if any(any(k in f.get('name', '') for k in ('双人', '三人', '多人')) or (f.get('note') and '与' in f.get('note', '') and '同步互动' in f.get('note', '')) for f in furn):
            tags.append('多人家具')
        if any(f['id'].startswith(('field_', 'bedroom_')) for f in furn):
            tags.append('探索与卧室')
    if any(a['id'] == 'walk' for a in manifest.get('actions', [])):
        tags.append('可走动')
    return tags


def main():
    students = json.loads((W / 'students-wave16-cn.json').read_text(encoding='utf8'))
    by_path = {v.get('PathName', '').lower(): v for v in students.values()}

    meta = {}
    for cj in sorted((R / 'characters').glob('*/character.json')):
        cid = cj.parent.name
        d = json.loads(cj.read_text(encoding='utf8'))
        if cid in OVERRIDES:
            sc, cl = OVERRIDES[cid]
        else:
            st = by_path.get(cid.lower()) or by_path.get(cid.split('_')[0].lower())
            sc = st.get('School', 'ETC') if st else 'ETC'
            cl = st.get('Club', 'EmptyClub') if st else 'EmptyClub'
        meta[cid] = {
            'school': SCHOOL_LABELS.get(sc, sc),
            'club': CLUB_LABELS.get(cl, cl),
            'tags': infer_tags(cid, d),
        }

    out = R / 'src/catalog-meta.json'
    out.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding='utf8')
    schools = sorted({v['school'] for v in meta.values()})
    clubs = sorted({v['club'] for v in meta.values()})
    tags = sorted({t for v in meta.values() for t in v['tags']})
    print(f'Wrote {out} ({len(meta)} characters, {len(schools)} schools, {len(clubs)} clubs, {len(tags)} tags)')
    print('Tags:', tags)


if __name__ == '__main__':
    main()
