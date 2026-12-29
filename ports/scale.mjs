// A separate implementation of factory-1. Node standard library only.
import {createHash} from "node:crypto";
import {pathToFileURL} from "node:url";

class Stream {
    constructor() {
        this.count = this.bytes = 0;
        this.hash = createHash("sha256");
    }
    append(item) {
        const data = JSON.stringify(item) + "\n";
        this.hash.update(data);
        this.bytes += Buffer.byteLength(data);
        this.count++;
    }
    finish() {
        return {count: this.count, bytes: this.bytes, sha256: this.hash.digest("hex")};
    }
}

function amount(value) {
    if (value == null) return value;
    const cents = String(Math.abs(value)).padStart(7, "0");
    return (value < 0 ? "-" : "") + cents.slice(0, -6) + "." + cents.slice(-6);
}

export function generate(rows, events, page_size, seed) {
    for (const [x, low, high] of [[rows,1,9999999], [events,0,1000000],
                                  [page_size,1,8192], [seed,0,65535]]) {
        if (!Number.isInteger(x) || x < low || x > high) throw Error("factory-1 argument out of range");
    }
    const table = new Map(), names = ["板", "Plate", "Rail, Ø", "Clip", "Guide", "Équerre", "Cafe\u0301"];

    function read(n, counts) {
        let value;
        if (table.has(n)) value = table.get(n);
        else switch (n % 10) {
            case 2: value = null; break;
            case 3: break;
            case 4: value = 0; break;
            default: value = ((17*n + seed + 80) % 97 - 21) * 125000;
        }
        const part = String(n).padStart(7, "0"), required = 1 + (seed+n+4)%5;
        const decision = value == null ? "unknown" : value < required * 1000000 ? "short" : "covered";
        if (counts) {
            counts[decision]++;
            if (value === undefined) counts.absent++;
            else if (value === null) counts.nulls++;
            else counts.known_micro += value;
        }
        return {part, job:"J"+part, label:names[n%7], required, on_hand:amount(value), decision};
    }

    const streams = {};
    function scan(name) {
        const stream = new Stream();
        const totals = {known_micro:0, covered:0, short:0, unknown:0, absent:0, nulls:0};
        for (let n=1; n<=rows; n++) stream.append([Math.ceil(n / page_size), read(n, totals)]);
        streams[name] = stream.finish();
        return totals;
    }

    const before = scan("initial");
    const log = new Stream(), outcomes = {applied:0, stale:0, recovered:0};
    let revision = 10;
    for (let slot=1; slot<=events; slot++) {
        const retry = slot%10 === 0, stale = slot%10 === 9;
        const id = retry ? slot-2 : slot, base = revision - Number(retry || stale);
        const n = id%5 ? 1+(seed+id*31)%Math.min(rows,64) : 1+(seed+id/5*104729)%rows;
        const next = ((7*id+seed)%25-6) * 250001;
        const status = retry ? "recovered" : stale ? "stale" : "applied";
        if (base === revision) {
            table.set(n, next);
            revision++;
        }
        const row = read(n);
        log.append([id,base,row.part,amount(next),status,revision,row]);
        outcomes[status]++;
    }
    streams.events = log.finish();
    return {recipe:{version:"factory-1",rows,events,page_size,seed},
            before, after:scan("final"), streams, revision, outcomes};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
    const args = process.argv.slice(2);
    if (args.length !== 4 || args.some(v => !/^\d+$/.test(v))) {
        console.error("Usage: node ports/scale.mjs rows events page_size seed");
        process.exitCode = 2;
    } else {
        console.log(JSON.stringify(generate(...args.map(Number))));
    }
}
