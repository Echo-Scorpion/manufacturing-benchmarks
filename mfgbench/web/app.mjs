const state = JSON.parse(document.getElementById("payload").textContent);
const $ = id => document.getElementById(id);
const num = value => value.toLocaleString("en-US");
const ms = value => (value/1e6).toFixed(2)+" ms";
const names = ["Fresh page","Confirm page","Turn page","Return to page 1","Lose reply",
               "Recover receipt","Late response","Stale update","Reopen stock","Revoke access"];
const captions = [
    ["Page 1 received","Part 0002 has an explicit null. Part 0003 omits its quantity. Both jobs remain unknown."],
    ["Page confirmed","The same revision and content tag confirm the cached page. No replacement rows crossed the wire."],
    ["Page 2 received","The selection starts at part 0501. The first page is no longer visible."],
    ["Back on page 1","An earlier request for this page is still in flight. Only the current request owns the view."],
    ["Reply interrupted","The receipt outcome is unknown. The table shows the last confirmed revision until the retry."],
    ["Receipt recovered","Exactly one receipt supplied three units to part 0002. Its job is now covered."],
    ["Old page suppressed","A delayed response from revision 10 arrived. The newer page and covered job stay in place."],
    ["Stale update rejected","A second change used revision 10. Part 0006 stays null and the committed revision stays at 11."],
    ["Committed page reopened","Reading from storage again confirms the same revision and one receipt."],
    ["Access revoked","The client discarded all rows and cached pages. A late reply cannot restore this view."]
];
const verdict = {page:"Verified",confirmed:"Verified",lost:"Pending",delta:"Recovered",
                 stale:"Rejected",denied:"Cleared",suppressed:"Suppressed"};
const make = (tag,value,cls) => {
    const e = document.createElement(tag);
    if (value!=null) e.textContent=value;
    if (cls) e.className=cls;
    return e;
};
const badge = (name,kind="") => make("span",name,"badge "+kind);
function metrics(container,pairs) {
    container.replaceChildren(...pairs.map(([key,value])=>{
        const group=make("div",null,"metric");
        group.append(make("span",key),make("strong",value));
        return group;
    }));
}
function quantity(row) {
    return !Object.hasOwn(row,"on_hand") ? "Absent" : row.on_hand===null ? "Null" : row.on_hand;
}
function cell(row,value,cls) {
    row.append(make("td",value,cls));
}
function decision(row) {
    const td = make("td");
    td.append(badge(row.decision[0].toUpperCase()+row.decision.slice(1),
        ({covered:"good",short:"warn",unknown:"info"})[row.decision]));
    return td;
}

let client, runId, step=-1, current=null, busy=false;
const paints = new Map();
const measurements = [];
window.measurements = measurements;
if (globalThis.PerformanceObserver?.supportedEntryTypes.includes("element")) {
    const monitor=new PerformanceObserver(list=>{
        for (const entry of list.getEntries()) {
            const mark=paints.get(entry.identifier);
            if (mark && entry.renderTime>=mark.start) {
                mark.paint_ms=entry.renderTime-mark.start;
                paints.delete(entry.identifier);
            }
        }
    });
    monitor.observe({type:"element",buffered:true});
}

function filterTable() {
    const text = $("search").value.trim().toLowerCase();
    const decisionFilter = $("filter").value;
    const rows = current?.rows??[];
    const matching = rows.filter(r =>
        (!decisionFilter || r.decision===decisionFilter) &&
        [r.part,r.label,r.job].some(t=>t.toLowerCase().includes(text)));
    const fragment = document.createDocumentFragment();
    for (const row of matching) {
        const tr = make("tr",null,row.decision);
        const n=quantity(row);
        cell(tr,row.part,"mono");
        cell(tr,row.label);
        cell(tr,n,"numeric "+(n==="Null" ? "null" : n==="Absent" ? "absent" : "mono"));
        cell(tr,row.job,"mono");
        cell(tr,row.required,"numeric");
        tr.append(decision(row));
        fragment.append(tr);
    }
    $("rows").replaceChildren(fragment);
    $("rows").closest(".tablewrap").scrollTop=0;
    $("found").textContent=num(matching.length)+" of "+num(rows.length)+" rows";
    $("empty").hidden=matching.length>0;
    $("empty").textContent=!rows.length ? "No inventory is visible." : "No matching records. Try another part or decision.";
}

async function draw(index,frame,mark) {
    current=frame;
    $("headline").textContent=captions[index][0];
    $("detail").textContent=captions[index][1];
    $("status").textContent=verdict[frame.outcome];
    $("status").className="badge "+(frame.pending?"warn":index>=6 && index!==8 ? "info":"good");
    const rows=frame.rows, focus=rows[frame.page===1 ? 1:0];
    $("useful").replaceChildren();
    if (focus) {
        const text=[focus.part,focus.label,"On hand "+quantity(focus),focus.job,
                    "Needs "+focus.required,focus.decision,"Rev "+frame.revision].join("  ·  ");
        const node=make("span",text);
        const id="verified-"+measurements.length;
        node.setAttribute("elementtiming",id);
        paints.set(id,mark);
        $("useful").append(node);
        mark.first_dom_ms=performance.now()-mark.start;
        // Let the validated summary paint independently of the full table.
        if (document.visibilityState==="visible" && !$("replay").hidden) {
            await new Promise(resolve=>{
                const timer=setTimeout(resolve,250);
                requestAnimationFrame(()=>requestAnimationFrame(()=>{
                    clearTimeout(timer);
                    resolve();
                }));
            });
            mark.preview_frame_ms=performance.now()-mark.start;
        }
    }
    metrics($("facts"),[["Revision",frame.revision??"–"],["Covered",rows.filter(r=>r.decision==="covered").length],
                         ["Short",rows.filter(r=>r.decision==="short").length],["Unknown",rows.filter(r=>r.decision==="unknown").length]]);
    $("page").textContent=frame.page ? "Stock · Page "+frame.page+" of 2" : "Stock";
    $("proof").textContent=frame.pending?"Awaiting receipt":frame.page ? "Exact match · r"+frame.revision : "Cache cleared";
    filterTable();
    mark.complete_dom_ms=performance.now()-mark.start;
    const before = performance.now();
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
        mark.second_frame_ms=performance.now()-mark.start;
        mark.frame_wait_ms=performance.now()-before;
    }));
}

async function receive(index,mark) {
    if (!state.live) {
        const result=structuredClone(state.events[index]);
        if (index===4) result.effects=null;
        return result;
    }
    const adapter=$("transport").value;
    const path="/event/"+runId+"/"+index+"/"+adapter;
    let response;
    try {
        response=await fetch(path,{method:"POST",cache:"no-store"});
    } catch (error) {
        if (index===4 && error instanceof TypeError) return {status:"lost",frame:null,effects:null};
        throw error;
    }
    check(response.ok,"Request failed ("+response.status+")");
    const payload=await response.json();
    mark.fetch_decode_ms=performance.now()-mark.start;
    mark.server_ns=Number(response.headers.get("X-Elapsed-Ns"));
    mark.body_bytes=Number(response.headers.get("Content-Length"));
    mark.logical_bytes=Number(response.headers.get("X-Logical-Bytes"));
    const resource=performance.getEntriesByName(response.url,"resource").at(-1);
    if (resource) {
        mark.browser_transfer_estimate=resource.transferSize;
        mark.browser_encoded_body=resource.encodedBodySize;
    }
    const frame=payload && adapter.startsWith("columns") ? fromColumns(payload) : payload;
    return {frame,status:response.headers.get("X-Status"),effects:Number(response.headers.get("X-Effects"))};
}

function navigation(index) {
    for (const [n,button] of [...$("steps").querySelectorAll("button")].entries()) {
        if (n===index) button.setAttribute("aria-current","step");
        else button.removeAttribute("aria-current");
        button.classList.toggle("done",n<index);
    }
    const selected=$("steps").querySelector("[aria-current]");
    if (selected && $("steps").scrollWidth>$("steps").clientWidth) {
        const track=$("steps");
        track.scrollLeft+=selected.getBoundingClientRect().left-track.getBoundingClientRect().left-
                          (track.clientWidth-selected.clientWidth)/2;
    }
    $("count").textContent=(index+1)+" / "+names.length;
    $("next").textContent=(names[index+1]??"Run again")+"  →";
}

function hideStock(){
    current=null;
    $("rows").replaceChildren();
    $("facts").replaceChildren();
    $("useful").replaceChildren();
    $("found").textContent="";
    $("proof").textContent="";
    $("page").textContent="Stock";
    $("empty").hidden=false;
    $("empty").textContent="Checking the requested page…";
}

async function go(target,reset=false) {
    if (busy) return;
    busy=true;
    const started=performance.now();
    $("replay").setAttribute("aria-busy","true");
    $("replay").dataset.checkpoint="loading";
    $("failure").hidden=true;
    $("failure").textContent="";
    $("transport").disabled=true;
    const controls=document.querySelectorAll("#steps button,#next,#restart");
    for (const c of controls) c.setAttribute("aria-disabled","true");
    try {
        if (reset || !client || target<=step) {
            step=-1;
            client=new Observer();
            runId=crypto.randomUUID().replaceAll("-","");
        }
        if (reset || step+1!==target || [0,1,2,3,5,8,9].includes(target)) {
            hideStock();
            $("headline").textContent="Validating inventory…";
            $("detail").textContent="The requested checkpoint must agree before it can be displayed.";
            $("status").textContent="Checking";
        }
        for (let i=step+1;i<=target;i++) {
            const mark={start:i===target && step+1===target ? started:performance.now(),
                        event:STEPS[i],adapter:state.live?$("transport").value:"embedded"};
            const token=client.begin(i);
            const result=await receive(i,mark);
            const frame=await client.finish(i,token,result);
            const actual=await fingerprint(frame);
            check(actual===state.proofs[i],"Decision mismatch at "+STEPS[i]);
            if (i===target) {
                mark.proof=actual;
                mark.rows=frame.rows.length;
                await draw(i,frame,mark);
                measurements.push(mark);
                if (measurements.length>2000) throw Error("Refresh to start another measurement session.");
            }
        }
        step=target;
        navigation(step);
        $("replay").dataset.checkpoint=STEPS[step];
    } catch (error) {
        step=-1;
        client=null;
        hideStock();
        $("headline").textContent="No verified result";
        $("detail").textContent="The display and comparison have been withheld.";
        $("empty").textContent="No inventory is visible.";
        $("status").textContent="Invalid";
        $("status").className="badge bad";
        $("failure").hidden=false;
        $("failure").textContent=error.message+". Restart to request a new history.";
        $("replay").dataset.checkpoint="invalid";
        navigation(-1);
    } finally {
        busy=false;
        $("replay").setAttribute("aria-busy","false");
        $("transport").disabled=false;
        for (const c of controls) c.removeAttribute("aria-disabled");
    }
}

function tabs() {
    const key=["replay","results","cases"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "replay";
    for (const section of document.querySelectorAll(".screen")) section.hidden=section.id!==key;
    for (const a of document.querySelectorAll("nav a")) {
        if (a.hash==="#"+key) a.setAttribute("aria-current","page");
        else a.removeAttribute("aria-current");
    }
    document.title="Manufacturing benchmarks · "+$(key).querySelector("h1").textContent;
}
