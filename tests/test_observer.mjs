// Client ownership can change while the content tag is being checked.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Observer,fromColumns} from "../mfgbench/web/reader.mjs";
const events=JSON.parse(readFileSync(0,"utf8"));
const page=events[0].frame;

const v=new Observer();
const token=v.begin(0);
const previous=v.accept(token,page);
v.begin(9);
assert.equal(await previous,"suppressed");
assert.equal(v.view,null);
assert.equal(v.cache.size,0);
const second=new Observer();
let req=second.begin(0);
for(const changed of [{rows:page.rows.slice(1)},{tag:"other"},{revision:-1}]) {
    await assert.rejects(second.accept(req,{...page,...changed}));
    assert.equal(second.view,null);
}
const clone=structuredClone(page);
assert.equal(await second.accept(req,clone),"page");
clone.rows[0].label="overwritten";
assert.equal(second.view.rows[0].label,"Plate");
req=second.begin(1);
await assert.rejects(second.accept(req,{...events[1].frame,base:"not-cached"}));
assert.equal(second.view,null);
await second.finish(1,req,events[1]);
for(let i=2;i<events.length;i++) await second.finish(i,second.begin(i),events[i]);
assert.equal(second.view,null);
assert.equal(second.cache.size,0);
const {rows,...header}=page;
assert.throws(()=>fromColumns([header,[["0001"],["Plate"],["J0001"],[2],[false],["0.000000"]]]));
console.log(JSON.stringify({passed:true}));
