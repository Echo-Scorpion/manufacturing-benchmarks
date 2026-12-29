// The report accepts only summaries recomputed by the offline audit.
function grid(headings,rows) {
    const scroller = make("div",null,"matrix");
    scroller.tabIndex=0;
    const table=make("table"), header=make("thead"),line=make("tr"),body=make("tbody");
    for (const item of headings) line.append(make("th",item));
    header.append(line);
    for (const row of rows) {
        const tr=make("tr");
        for (const item of row) cell(tr,item);
        body.append(tr);
    }
    table.append(header,body);
    scroller.append(table);
    return scroller;
}
function disclosure(parent,title) {
    const section=make("details");
    section.append(make("summary",title));
    parent.append(section);
    return section;
}
const runs=state.reports.filter(r=>r.format==="paired-delivery/1");
const host=r=>r.system+" · "+r.cpus+" CPU"+(r.cpus===1?"":"s")+" · Python "+r.python;
const bits=n=>num(n)+" B";
const titles={fresh:"Fresh page",confirmed:"Confirmation",turn:"Page turn",delta:"One-row change",
              resync:"Full resync",generated:"Generate and read"};
function chart() {
    const run=runs[Number($("run").value)];
    const operation=$("event").value;
    const orderSeed=run.design.seed+2*run.design.events.indexOf(operation);
    const x=run.summary[operation];
    const t=x.complete_ns,first=x.first_useful_ns,p=$("chart");
    const arms=["baseline","candidate"], names=run.adapters;
    const labels={tradeoff:"Tradeoff",improvement:"Improvement",inconclusive:"Inconclusive",regression:"Regression"};
    const color={tradeoff:"warn",improvement:"good",inconclusive:"info",regression:"bad"};
    const head=make("div",null,"headline");
    head.append(make("h2","Time to complete text view"),badge(labels[x.decision],color[x.decision]));
    p.replaceChildren(head);
    const a=t.baseline.median,b=t.candidate.median;
    const delta=Math.abs(t.change_pct).toFixed(1)+"% "+(b<a?"less time":b===a?"difference":"more time");
    p.append(make("p",delta+" at the median · "+t.baseline.count+" pairs · "+run.design.page_size+
        " rows · "+run.design.profile+" · "+host(run)+" · run seed "+run.design.seed+
        (x.risks.length?". Check "+x.risks.join(", ")+".":"")));
    const bars=make("div",null,"chart");
    for (const [i,value] of [a,b].entries()) {
        const row=make("div",null,"bar"),track=make("div",null,"track"),bar=make("i");
        bar.style.width=(100*value/Math.max(a,b))+"%";
        track.append(bar);
        row.append(make("span",names[i]),track,make("b",ms(value)));
        bars.append(row);
    }
    p.append(bars);
    const costs=arms.map(k=>x.arms[k].bytes);
    p.append(grid(["Measure",...names],[
        ["First useful text row",...arms.map(k=>ms(first[k].median))],
        ["Complete p95",...arms.map(k=>t[k].p95==null?"Below 40 pairs":ms(t[k].p95))],
        ...(t.baseline.p99==null ? [] : [["Complete p99",...arms.map(k=>ms(t[k].p99))]]),
        ["Complete median absolute deviation",...arms.map(k=>ms(t[k].mad))],
        ["Response before compression",...costs.map(b=>bits(b.serialized))],
        ["Framed request + response",...costs.map(b=>bits(b.framed))],
        ["Peak traced allocation",...arms.map(k=>bits(run.allocations[operation][k]))]
    ]));
    const detail=disclosure(p,"Stage timings and evidence");
    detail.append(make("p","Stage medians are measured separately. They need not sum to the operation median. Browser paint is measured in its own run."),
       grid(["Stage",...names],Object.keys(x.arms.baseline.stages_ns).map(key=>[
           key.replaceAll("_"," "),...arms.map(k=>ms(x.arms[k].stages_ns[key].median))])),
       make("p","Paired change "+t.paired_change_pct.toFixed(2)+"% · Sign test p "+t.sign_p.toPrecision(3)+
           " · Order seed "+orderSeed),make("pre","Evidence SHA-256\n"+run.id+"\nSource SHA-256\n"+run.source));
}
function results() {
    if (runs.length) {
        $("comparison").hidden=false;
        runs.forEach((r,i)=>{
            $("run").add(new Option(r.adapters.join(" → ")+" · "+r.design.profile+" · "+
                r.design.page_size+" rows · "+host(r)+" · seed "+r.design.seed,String(i)));
        });
        function switchRun() {
            const run=runs[Number($("run").value)];
            $("event").replaceChildren(...Object.keys(run.summary).map(k=>new Option(titles[k]||k,k)));
            chart();
        }
        $("run").onchange=switchRun;
        $("event").onchange=chart;
        switchRun();
    } else {
        const card=make("article",null,"card padded");
        card.append(make("h2","No paired measurements attached"),make("p","Create a verified comparison and open its HTML report."),
           make("pre","python -m mfgbench compare --output trial.json\npython -m mfgbench report results.html --evidence trial.json"));
        $("summary").append(card);
    }
    for (const r of state.reports.filter(r=>!runs.includes(r))) {
        const s=r.summary;
        let section;
        if (r.format==="calibration/1") {
            section=disclosure($("additional"),"Latency controls · "+host(r));
            section.append(make("p",s.detected+" of "+s.outcomes.length/2+" delays detected. "+
                s.false_improvements+" false improvements and "+s.false_regressions+" false regressions in unchanged trials."),
                grid(["Trial","Delay","Change","Result"],s.outcomes.map(x=>[x.trial,x.penalty_pct+"%",
                    x.change_pct.toFixed(1)+"%",x.decision])));
        } else if (r.format==="drawings/1") {
            section=disclosure($("additional"),"Drawing revisions · "+host(r));
            section.append(make("p","Two revisions and one changed page. Storage includes index data. Requested bytes include the manifest."),
                grid(["Layout","Storage","Three pages","Dense page","Prepare","Select"],
                    Object.entries(s).map(([key,x])=>[key,bits(x.stored),bits(x.select_bytes),
                    bits(x.dense_bytes),ms(x.prepare_ns.median),ms(x.select_ns.median)])));
        } else if (r.format==="scheduled/1") {
            section=disclosure($("additional"),"Scheduled arrivals · "+r.adapter+" · "+host(r));
            section.append(make("p",s.attempted+" scheduled, "+s.completed+" completed, "+s.late+" late and "+
                s.dropped+" dropped. "+r.design.interval_ms+" ms apart, with a "+r.design.deadline_ms+
                " ms deadline. "+(100*s.on_time_rate).toFixed(1)+"% on time."),
                grid(["Measure","Median","p95","Observations"],[
                    ["Time in queue",s.queue_ns],["Service",s.service_ns],
                    ["Scheduled to view",s.scheduled_to_view_ns],["Harness overhead",s.harness_ns]
                ].filter(([,x])=>x).map(([label,x])=>[label,ms(x.median),x.p95==null?"Below 40":ms(x.p95),x.count])));
        } else if (r.format==="browser/1") {
            section=disclosure($("additional"),"Browser display · "+host(r));
            section.append(make("p",s.checkpoints+" checkpoints checked across "+num(s.visible_rows)+
                " rows. Element Timing recorded "+s.painted+" checkpoint paints. Fresh-page trials are separate."),
                make("p","First paint measures the useful row. Complete DOM means all rows are inserted. It does not establish when every pixel was painted."));
            const rows=Object.entries(s.fresh).map(([label,x])=>{
                const point=(measure,key="median")=>measure?.[key]==null?"Unavailable":measure[key].toFixed(2)+" ms";
                return [label,x.first_dom_ms.count,point(x.first_dom_ms),point(x.paint_ms),
                    point(x.complete_dom_ms),point(x.complete_dom_ms,"p95"),bits(x.body_bytes.median)];
            });
            if (rows.length) section.append(grid(["Delivery","Runs","First DOM","First paint","Complete DOM","Complete p95","Body"],rows));
        } else if (r.format==="components/1") {
            section=disclosure($("additional"),"Prepared frame · "+r.design.workload+" · "+r.adapters.join(" → ")+" · "+host(r));
            const sides=[s.baseline,s.candidate];
            section.append(make("p",num(r.design.rows)+" rows, "+r.design.pairs+
                " pairs. Stage medians exclude preparation, delivery and display. Compare complete operations above before choosing an adapter."),
                grid(["Measure",...r.adapters],[
                    ["Serialized",...sides.map(x=>bits(x.serialized))],
                    ["Payload",...sides.map(x=>bits(x.payload))],
                    ...["serialize","compress","decompress","decode"].map(key=>[
                        key[0].toUpperCase()+key.slice(1),...sides.map(x=>ms(x[key].wall_ns.median))]),
                    ...["serialize","decode"].map(key=>[key==="serialize"?"Rows encoded / s":"Rows decoded / s",
                        ...sides.map(x=>x[key].rows_per_second==null?"Unavailable":num(x[key].rows_per_second))])
                ]));
        } else {
            section=disclosure($("additional"),r.format+" · "+host(r));
            section.append(make("pre",JSON.stringify(s,null,2)));
        }
        section.append(make("p","Verified evidence · "+r.id.slice(0,16),"mono"));
    }
}

function examples() {
    const {expected,patches}=state.twins;
    const controls=make("div",null,"controls"),info=make("div",null,"kpis"),out=make("div");
    $("twins").append(controls,info,out);
    const decisions=expected.after;
    metrics(info,[["Known units",(decisions.known_micro/1e6).toFixed(6)],["Covered",decisions.covered],
                  ["Short",decisions.short],["Unknown",decisions.unknown]]);
    function select(index) {
        const job=expected.covered[index];
        Array.from(controls.children).forEach((e,i)=>e.setAttribute("aria-pressed",String(i===index)));
        out.replaceChildren(make("h2",job+" is covered"),
            make("p","Stock changed only on part "+patches[index].part+". The other job still has a null quantity. The five summary counts and known sum cannot identify which job is covered."),
            grid(["Part","Job","On hand","Decision"],patches.map((r,i)=>[
               r.part,"J"+r.part,i===index?r.on_hand:"Null",i===index?"Covered":"Unknown"])));
    }
    patches.forEach((x,i)=>{
        const b=make("button","Receive for "+x.part);
        b.onclick=()=>select(i);
        controls.append(b);
    });
    select(0);
    const captions={"stock-history":"Inventory movements","bom-revisions":"Effective bill of materials",
        "skewed-demand":"Allocation under skewed demand","slot-lineage":"Accepted and installed parts",
        "kit-handoff":"Receipt, clearance and machine handoff","cut-list":"Cut lengths and material loss",
        "stock-history-017":"Late postings and reversals"};
    for (const item of state.cases) {
        const group=disclosure($("catalog"),captions[item.id]??item.id);
        const split=make("div",null,"split");
        for (const key of ["input","expected"]) {
            const block=make("div");
            block.append(make("h3",key==="input"?"Fictional input":"Reviewed answer"),
                         make("pre",JSON.stringify(item[key],null,2)));
            split.append(block);
        }
        group.append(make("p",item.id+" · version "+item.version),split);
    }
}

function init(){
    $("mode").textContent=state.live?"Loopback":"Offline";
    $("choice").hidden=!state.live;
    $("preflight").textContent=state.verified+" reference checks passed";
    names.forEach((name,i)=>{
        const button=make("button");
        const number=make("span",String(i+1).padStart(2,"0"),"num");
        number.setAttribute("aria-hidden","true");
        button.append(number,make("span",name));
        button.onclick=()=>go(i);
        const listItem=make("li");
        listItem.append(button);
        $("steps").append(listItem);
    });
    $("search").oninput=filterTable;
    $("filter").onchange=filterTable;
    $("next").onclick=()=>go((step+1)%names.length);
    $("restart").onclick=()=>go(0,true);
    $("transport").onchange=()=>go(0,true);
    addEventListener("hashchange",tabs);
    addEventListener("resize",()=>navigation(step));
    examples();
    results();
    tabs();
    go(0,true);
}
init();
