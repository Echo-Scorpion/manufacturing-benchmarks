// Independent recipe v1 consumer. Node 22.21+ with native type stripping, no npm packages or Python calls.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

type Row = { part: string, label: string, on_hand?: string | null };
type Job = { job: string, part: string, required: number };
type Packet = {
    version: bigint, seed: bigint, count: bigint, page_size: bigint, revision: bigint,
    patch: null | { base: bigint, part: string, on_hand: string }
};

function requireThat(condition: boolean, reason: string): asserts condition {
    if (!condition) throw new Error(reason);
}

export function parse(source: string) {
    // Reject duplicates even when two different escape sequences spell the same key.
    const stack: Set<string>[] = [];
    for (const match of source.matchAll(/"(?:[^"\\]|\\.)*"|[{}]/g)) {
        const token = match[0];
        if (token === "{") stack.push(new Set());
        else if (token === "}") stack.pop();
        else if (/^\s*:/.test(source.slice(match.index! + token.length))) {
            const name = JSON.parse(token), names = stack.at(-1);
            requireThat(!!names && !names.has(name), "duplicate or misplaced key");
            names.add(name);
        }
    }
    return JSON.parse(source, (_k: string, value: unknown, ctx: {source: string}) => {
        if (typeof value !== "number") return value;
        requireThat(/^[0-9]+$/.test(ctx.source) || ctx.source === "-0", "expected a nonnegative integer");
        return BigInt(ctx.source);
    });
}

export function stringify(value: unknown) {
    return JSON.stringify(value, (_, v) =>
        typeof v === "bigint" ? JSON.rawJSON(v.toString()) : v);
}

function keys(value: object, expected: string) {
    requireThat(value !== null && typeof value === "object" && !Array.isArray(value) &&
        Object.keys(value).sort().join(" ") === expected &&
        Object.keys(value).length === expected.split(" ").length &&
        expected.split(" ").every(k => Object.hasOwn(value, k)), "incorrect fields");
}

function amount(value: string) {
    requireThat(typeof value === "string" && /^-?[0-9]+\.[0-9]{6}$/.test(value),
        "quantity must have six decimal places");
    const n = BigInt(value.replace(".", ""));
    requireThat(n !== 0n || !value.startsWith("-"), "negative zero");
    return n;
}

function inspect(stock: Row[], work: Job[]) {
    const total = {known_micro: 0n, nulls: 0, absent: 0, covered: 0, short: 0, unknown: 0};
    const lookup = new Map(stock.map(r => [r.part, r]));
    const results = work.map(j => {
        const row = lookup.get(j.part)!;
        let decision: "covered" | "short" | "unknown" = "unknown";
        if (!Object.hasOwn(row, "on_hand")) total.absent++;
        else if (row.on_hand === null) total.nulls++;
        else {
            const n = amount(row.on_hand!);
            total.known_micro += n;
            decision = n >= BigInt(j.required) * 1000000n ? "covered" : "short";
        }
        total[decision]++;
        return {job: j.job, part: j.part, decision};
    });
    return {total, results};
}

export function evaluate(p: Packet) {
    keys(p, "count page_size patch revision seed version");
    const natural = (n: unknown) => typeof n === "bigint" && n >= 0n;
    requireThat(p.version === 1n && natural(p.revision) && natural(p.count) && p.count <= 9999n &&
        natural(p.seed) && p.seed < 9n && natural(p.page_size) && p.page_size > 0n, "invalid recipe");
    const rows: Row[] = [], jobs: Job[] = [], pages: string[][] = [];
    const eighths = ["-0.500000","-0.375000","-0.250000","-0.125000","0.000000",
                     "0.125000","0.250000","0.375000","0.500000"];
    for (let i = 0; i < Number(p.count); i++) {
        const part = String(i + 1).padStart(4, "0"), index = Number(p.seed) + i;
        switch (i % 4) {
            case 0: rows.push({part, label: "Plate", on_hand: eighths[index % 9]}); break;
            case 1: rows.push({part, label: "Rail, Ø", on_hand: null}); break;
            case 2: rows.push({part, label: "Clip"}); break;
            default: rows.push({part, label: "Guide", on_hand: "0.000000"});
        }
        jobs.push({part, job: "J" + part, required: index % 3 + 1});
        if (!pages.length || BigInt(pages.at(-1)!.length) === p.page_size) pages.push([]);
        pages.at(-1)!.push(part);
    }
    let status = "snapshot", final_revision = p.revision;
    const working = structuredClone(rows);
    if (p.patch !== null) {
        const change = p.patch;
        keys(change, "base on_hand part");
        requireThat(natural(change.base) && typeof change.part === "string", "invalid patch");
        amount(change.on_hand);
        status = "stale";
        if (change.base === p.revision) {
            const target = working.find(r => r.part === change.part);
            requireThat(!!target, "unknown applicable part");
            target.on_hand = change.on_hand;
            final_revision++;
            status = "applied";
        }
    }
    const initial = inspect(rows, jobs), final = inspect(working, jobs);
    return {
        snapshot: {status, rows, jobs, pages, before: initial.total, after: final.total, final_revision},
        initial_decisions: initial.results, final_rows: working, final_decisions: final.results,
    };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
    try {
        const batch = process.argv[2] === "--batch";
        const input = readFileSync(batch ? 0 : join(process.argv.at(-1)!, "input.json"));
        const data = parse(new TextDecoder("utf-8", {fatal: true}).decode(input));
        const result = batch ? data.map(evaluate) : evaluate(data);
        process.stdout.write(stringify(batch || process.argv[2] === "--evidence" ?
            result : result.snapshot) + "\n");
    } catch (error) {
        console.error("Invalid inventory packet:", (error as Error).message);
        process.exitCode = 2;
    }
}
