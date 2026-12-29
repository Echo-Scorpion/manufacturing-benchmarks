// A separate consumer for the 500-row receipt scenario. No expected rows are inputs.
export const STEPS = ["fresh", "confirmed", "turn", "return", "interrupted",
                      "recovered", "late", "stale", "reopened", "revoked"];
const generations = [1,2,3,5,null,6,null,null,7,null];

function check(ok, detail) {
    if (!ok) throw new Error(detail);
}

function canonical(value) {
    if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
    if (value !== null && typeof value === "object")
        return "{" + Object.keys(value).sort().map(k => JSON.stringify(k)+":"+canonical(value[k])).join(",") + "}";
    return JSON.stringify(value);
}

export async function fingerprint(value) {
    const raw = new TextEncoder().encode(canonical(value));
    const hash = await crypto.subtle.digest("SHA-256",raw);
    return Array.from(new Uint8Array(hash),x => x.toString(16).padStart(2,"0")).join("");
}

function exactKeys(obj, expected) {
    check(obj && !Array.isArray(obj) && typeof obj === "object" &&
          canonical(Object.keys(obj).sort()) === canonical(expected.split(" ").sort()),"Wrong field set");
}

export function displayRow(row, number) {
    const has = Object.hasOwn(row,"on_hand");
    exactKeys(row,"job part label required"+(has ? " on_hand" : ""));
    const id = String(number).padStart(4,"0");
    check(row.part===id && row.job==="J"+id && typeof row.label==="string" &&
        Number.isSafeInteger(row.required) && row.required>0,"Invalid stock or job identity");
    let decision = "unknown";
    if (has && row.on_hand!==null) {
        const v = row.on_hand;
        check(typeof v==="string" && /^-?[0-9]+\.[0-9]{6}$/.test(v),"Invalid precision");
        const millionths = BigInt(v.replace(".",""));
        check(!v.startsWith("-") || millionths!==0n,"Signed zero");
        decision = millionths >= 1000000n*BigInt(row.required) ? "covered" : "short";
    }
    return {...row,decision};
}

export function fromColumns(packet) {
    check(Array.isArray(packet) && packet.length===2, "Expected a header and columns");
    const [header,columns] = packet;
    exactKeys(header,"owner revision total tag kind base");
    check(columns.length===6 && columns.every(v=>Array.isArray(v)&&v.length===columns[0].length),
          "Column lengths differ");
    const rows = columns[0].map((part,i)=>{
        const row = {part,label:columns[1][i],job:columns[2][i],required:columns[3][i]};
        const present = columns[4][i], amount = columns[5][i];
        check(typeof present==="boolean" && (present || amount===null),"Invalid presence column");
        if (present) row.on_hand=amount;
        return row;
    });
    return {...header,rows};
}

export class Observer {
    generation = 0;
    epoch = 0;
    water = 0;
    cache = new Map();
    view = null;
    owner = null;
    pending = false;

    begin(index) {
        const token = ++this.epoch;
        const gen = generations[index];
        if (index===8 || index===9) this.cache.clear();
        if (index===9) {
            this.owner = this.view = null;
            this.pending = false;
        } else if (index===4) {
            this.pending = true;
        } else if (gen) {
            check(gen>this.generation,"Retired request");
            this.generation = gen;
            this.owner = {generation:gen,scope:"west",stream:"inventory",query:"all",
                          page:index===2 ? 2 : 1,size:500};
            this.view = null;
            this.pending = true;
        }
        return token;
    }

    async accept(token,frame) {
        if (token!==this.epoch || !this.pending || !this.owner ||
            canonical(frame.owner)!==canonical(this.owner)) return "suppressed";
        exactKeys(frame,"owner revision total tag kind base rows");
        const {owner,revision,total,tag,kind,base} = frame;
        check(Number.isSafeInteger(revision) && revision>=this.water && total===1000,"Old or invalid revision");
        const key = [owner.scope,owner.stream,owner.query,owner.page,owner.size];
        const old = this.cache.get(canonical(key));
        let rows = frame.rows;
        check(Array.isArray(rows),"Missing rows");
        if (kind==="page") {
            check(base===null,"Unexpected page base");
        } else {
            check(old && old.tag===base && old.total===total,"Missing baseline");
            if (kind==="confirmed") {
                check(rows.length===0 && revision===old.revision,"Invalid confirmation");
                rows = old.rows;
            } else {
                check(kind==="delta" && rows.length===1 && revision===old.revision+1,"Incomplete change");
                const patch = rows[0];
                check(old.rows.some(r=>r.part===patch.part),"Unknown changed part");
                rows = old.rows.map(row=>row.part===patch.part ? patch : row);
            }
        }
        check(rows.length===owner.size,"Truncated page");
        if (old?.revision===revision) check(old.tag===tag,"Inconsistent revision");
        const records = structuredClone(rows);
        const visible = records.map((row,i)=>displayRow(row,(owner.page-1)*owner.size+i+1));
        const proof = await fingerprint([key,revision,total,records]);
        // A callback can retire during asynchronous validation. Check ownership again.
        if (token!==this.epoch || !this.owner || !this.pending) return "suppressed";
        check(proof===tag,"Page integrity check failed");
        this.cache.set(canonical(key),{tag,total,revision,rows:records});
        this.view = {revision,rows:visible};
        this.water = revision;
        this.pending = false;
        return kind;
    }

    async finish(index,token,reply) {
        check(token===this.epoch,"Retired request");
        const status = reply.frame ? await this.accept(token,reply.frame) : reply.status;
        check(token===this.epoch,"Retired response");
        if (generations[index]) check(this.view && !this.pending,"No complete page");
        if (index===4) check(status==="lost" && this.pending,"Missing interrupted commit");
        if (index===9) check(!this.view && !this.cache.size && status==="denied","Revocation failed");
        return {event:STEPS[index],outcome:status,generation:this.generation,
                page:this.owner?.page??null,revision:this.view?.revision??null,
                effects:reply.effects,pending:this.pending,rows:this.view?.rows??[]};
    }
}
