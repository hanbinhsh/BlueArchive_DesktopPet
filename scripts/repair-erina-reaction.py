"""Reconnect Erina's original fixed-Y café reaction emitters."""
import UnityPy

from coverage_source import ASSETS, ROOT, CachedBundles
from glb import load, save


def main():
    source = next((ASSETS / 'selected').glob('assets-_mx-characters-ch0321-*-prefabs-*.bundle'))
    env = UnityPy.load(str(source))
    bundles = CachedBundles()
    model = ROOT / 'characters/erina/model.glb'
    doc, binary = load(model)
    emitters = ('action_fx_283__fx_bill_Y', 'action_fx_340_fx_bill_Y')
    for name in emitters:
        node = next(n for n in doc['nodes'] if n['name'] == name)
        extras = node['extras']
        cab, path_id = extras['BA_sourceObjectId'].split(':')
        obj = env.cabs[cab.lower()].objects[int(path_id)].read()
        for ref in obj.m_Component:
            component = bundles.resolve(env, ref.component)
            if component.object_reader.type.name != 'MonoBehaviour':
                continue
            if bundles.resolve(env, component.m_Script).m_ClassName != 'FxBillboard':
                continue
            data = component.object_reader.read_typetree()
            if data['m_Enabled']:
                extras['BA_fxBillboard'] = {'fixedY': bool(data['FixedY'])}
                break
        else:
            raise ValueError(f'Missing enabled FxBillboard for {name}')
    save(model, doc, binary)


if __name__ == '__main__':
    main()
