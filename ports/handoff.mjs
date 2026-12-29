// Consume the server messages only. This file never opens the answer key.
import {readFileSync,existsSync} from "node:fs";
import {join} from "node:path";
const source = new URL("../mfgbench/web/reader.mjs",import.meta.url);
const {Observer} = await import(existsSync(source) ? source.href : new URL("../web/reader.mjs",import.meta.url).href);

function unpack(path) {
    const frames = JSON.parse(readFileSync(join(path,"wire.json"),"utf8"));
    if (frames.length!==8) throw Error("Expected eight wire messages");
    const events = JSON.parse(readFileSync(join(path,"events.json"),"utf8"));
    return events.map(({status,effects,frame_index})=>({
        status,effects,frame:frame_index===null ? null : frames[frame_index]
    }));
}

const data = process.argv[2]==="--stdin" ? JSON.parse(readFileSync(0,"utf8")) : unpack(process.argv[2]);
if (data.length!==10) throw Error("Expected ten checkpoints");
const reader = new Observer(), output = [];
for (let i=0;i<data.length;i++) {
    output.push(await reader.finish(i,reader.begin(i),data[i]));
}
const retired = process.argv[2]==="--stdin" ? data[6].frame :
    JSON.parse(readFileSync(join(process.argv[2],"wire.json"),"utf8"))[7];
if (await reader.accept(reader.epoch,retired)!=="suppressed" || reader.view)
    throw Error("Access after revocation");
process.stdout.write(JSON.stringify(output)+"\n");
