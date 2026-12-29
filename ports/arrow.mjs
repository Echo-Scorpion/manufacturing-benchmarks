// Read the six primitive columns in the integration JSON interchange profile.
import {readFileSync} from "node:fs";
import {deepStrictEqual as equal,ok} from "node:assert/strict";

export function readBatch(file) {
    const names=["part","label","job","required","has_on_hand","on_hand"];
    const fields=file.schema.fields;
    equal(fields.map(f=>f.name),names);
    equal(fields.map(f=>f.type.name),["utf8","utf8","utf8","int","bool","utf8"]);
    equal(fields.map(f=>f.nullable),[false,false,false,false,false,true]);
    equal(fields[3].type,{name:"int",bitWidth:32,isSigned:false});
    equal(file.batches.length,1);
    const {columns,count}=file.batches[0];
    ok(Number.isSafeInteger(count) && count>=0);
    equal(columns.map(c=>c.name),names);
    const rows=Array.from({length:count},()=>({}));
    for (let j=0;j<columns.length;j++) {
        const c=columns[j];
        equal([c.count,c.DATA.length,c.VALIDITY.length],[count,count,count]);
        const text=fields[j].type.name==="utf8";
        if (text) {
            equal(c.OFFSET.length,count+1);
            equal(c.OFFSET[0],0);
        }
        let offset=0;
        for (const [i,value] of c.DATA.entries()) {
            const valid=c.VALIDITY[i];
            ok(valid===1 || (j===5 && valid===0));
            if (text) {
                equal(typeof value,"string");
                offset+=Buffer.byteLength(value,"utf8");
                equal(c.OFFSET[i+1],offset);
            } else if (j===4) ok(value===0 || value===1);
            else ok(Number.isInteger(value) && value>0 && value<2**32);
            if (j===5 && columns[4].DATA[i]===0) {
                equal(valid,0);
            } else if (j!==4) {
                rows[i][c.name]=valid ? value:null;
            }
        }
    }
    return rows;
}

const input=JSON.parse(readFileSync(process.argv[2]||0,"utf8"));
console.log(JSON.stringify(readBatch(input)));
