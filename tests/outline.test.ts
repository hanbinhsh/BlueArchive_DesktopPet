import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {ModelOutline,hasBakedOutlineNormal,smoothOutlineNormals} from '../src/model-outline';
import {normalizeSettings} from '../src/shared';
import {visiblePoseBounds} from '../src/framing';

test('outline migration keeps the switch and validates wiki percentage width and style',()=>{
 assert.equal(normalizeSettings({outline:true}).outlineWidth,38);
 assert.equal(normalizeSettings({}).outlineStyle,'official');
 assert.equal(normalizeSettings({outlineStyle:'wiki'}).outlineStyle,'wiki');
 assert.equal(normalizeSettings({outlineStyle:'official'}).outlineStyle,'official');
 for(const [input,expected] of [[-2,0],[500,400],[38,38],[NaN,38],[Infinity,38]])assert.equal(normalizeSettings({outlineWidth:input}).outlineWidth,expected);
});
test('outline normals weld UV seams without modifying original shading normals',()=>{
 const g=new THREE.BoxGeometry().toNonIndexed(),before=g.getAttribute('normal').array.slice();smoothOutlineNormals(g);
 const p=g.getAttribute('position'),n=g.getAttribute('smoothNormal');
 for(let i=0;i<p.count;i++)for(let j=i+1;j<p.count;j++)if(p.getX(i)===p.getX(j)&&p.getY(i)===p.getY(j)&&p.getZ(i)===p.getZ(j))assert.deepEqual([n.getX(i),n.getY(i),n.getZ(i)],[n.getX(j),n.getY(j),n.getZ(j)]);
 assert.deepEqual(g.getAttribute('normal').array,before);g.dispose();
});
test('outline follows hidden parents, excludes transparent FX, and leaves picking/framing unchanged',()=>{
 const root=new THREE.Group(),g=new THREE.BoxGeometry(),opaque=new THREE.MeshBasicMaterial(),water=new THREE.MeshBasicMaterial({transparent:true});
 const body=new THREE.Mesh(g,opaque),fx=new THREE.Mesh(g,water);root.add(body,fx);
 const before=visiblePoseBounds(root),outline=new ModelOutline(root);outline.apply(true,38);
 assert.equal(outline.meshes.length,1);assert.equal(outline.meshes[0].parent,body);
 assert.deepEqual(visiblePoseBounds(root),before);const hits:THREE.Intersection[]=[];outline.meshes[0].raycast(new THREE.Raycaster(),hits);assert.equal(hits.length,0);
 assert.ok(Math.abs((outline.meshes[0].material as THREE.ShaderMaterial).uniforms.outlineWidth.value-.00076)<1e-12);
 body.visible=false;let visible=0;root.traverseVisible(o=>{if(o.userData.isOutline)visible++;});assert.equal(visible,0);
 const vs=(outline.meshes[0].material as THREE.ShaderMaterial).vertexShader;
 assert.match(vs,/skinScale=length\(objectNormal\)/);
 assert.match(vs,/smoothstep\(\.02,\.1,skinScale\)/);
 assert.doesNotMatch(vs,/vec4\(2\.,2\.,2\.,1\.\)/);
 outline.dispose();assert.equal(body.children.length,0);g.dispose();opaque.dispose();water.dispose();
});
test('outline uses Unity-exact depthWrite BackSide on Hair_Alpha, detects baked TANGENT normals, and switches official vs wiki style',()=>{
 const root=new THREE.Group(),g=new THREE.BoxGeometry();
 // Bake outward outline normals into TANGENT (matching Blue Archive OL_* meshes)
 const nrm=g.getAttribute('normal'),tang=new Float32Array(nrm.count*4);
 for(let i=0;i<nrm.count;i++){tang[i*4]=nrm.getX(i);tang[i*4+1]=nrm.getY(i);tang[i*4+2]=nrm.getZ(i);tang[i*4+3]=-1;}
 g.setAttribute('tangent',new THREE.BufferAttribute(tang,4));
 assert.equal(hasBakedOutlineNormal(g),true);

 const map=new THREE.DataTexture(new Uint8Array([240,230,210,200]),1,1);
 const hairAlpha=new THREE.MeshBasicMaterial({name:'CH0339_Hair_Alpha',transparent:true,map});
 const haloMat=new THREE.MeshBasicMaterial({name:'CH0339_Halo'});
 const glasses=new THREE.MeshBasicMaterial({name:'CH0293_Body_Alpha',transparent:true});
 const simpleGlass=new THREE.MeshBasicMaterial({name:'CH0339_Hair_Alpha',transparent:true});
 simpleGlass.userData.BA_sourceShader='MX/C-Simple-Transparent';
 const bangs=new THREE.Mesh(g,hairAlpha),halo=new THREE.Mesh(g,haloMat),lens=new THREE.Mesh(g,glasses),prop=new THREE.Mesh(g,simpleGlass);
 halo.name='CH0339_Halo';
 root.add(bangs,halo,lens,prop);

 const outline=new ModelOutline(root);
 assert.equal(outline.meshes.length,2);
 const hairHull=outline.meshes.find(m=>m.parent===bangs)!,haloHull=outline.meshes.find(m=>m.parent===halo)!;
 const hm=hairHull.material as THREE.ShaderMaterial;
 assert.equal(hm.side,THREE.BackSide);
 assert.equal(hm.transparent,true);
 assert.equal(hm.depthWrite,false);
 assert.equal(hm.stencilWrite,false);
 assert.equal(hm.defines?.USE_BAKED_OUTLINE_NORMAL,'');
 assert.equal(hairAlpha.depthWrite,true);
 assert.ok(hairAlpha.alphaTest>=.05);
 assert.equal(hairHull.renderOrder,1);
 assert.equal(hm.uniforms.baseMap.value,map);

 // Official mode: hides halo outline and sets uOfficial=1
 outline.apply(true,38,true,38,'official');
 assert.equal(hairHull.visible,true);
 assert.equal(haloHull.visible,false);
 assert.equal(hm.uniforms.uOfficial.value,1);

 // Wiki mode: shows halo outline and sets uOfficial=0
 outline.apply(true,38,true,38,'wiki');
 assert.equal(hairHull.visible,true);
 assert.equal(haloHull.visible,true);
 assert.equal(hm.uniforms.uOfficial.value,0);

 outline.dispose();g.dispose();map.dispose();hairAlpha.dispose();haloMat.dispose();glasses.dispose();simpleGlass.dispose();
});
