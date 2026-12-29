// Optional Playwright check. Keep Node and the browser outside the reference dependency set.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const config=JSON.parse(readFileSync(0,"utf8"));
const events=config.answers;
const errors=[];
const records=[];
const cap=async(page,name)=>{
    if (config.capture) await page.screenshot({path:join(config.capture,name+".png"),timeout:90000});
};

async function ready(page,expected,index) {
    await page.waitForFunction(({expected,index})=>{
        const r=document.getElementById("replay");
        return r.getAttribute("aria-busy")==="false" &&
            (r.dataset.checkpoint==="invalid" || (r.dataset.checkpoint===expected &&
            window.measurements.length>index && window.measurements.at(-1)?.second_frame_ms != null));
    },{expected,index});
    const failure=await page.locator("#failure").innerText();
    assert.equal(await page.locator("#replay").getAttribute("data-checkpoint"),expected,failure);
    // The observer runs asynchronously. Let it drain after the timed operation.
    // Never fill a missing paint with a frame or DOM timestamp.
    const pending=await page.evaluate(()=>PerformanceObserver.supportedEntryTypes.includes("element")
        && window.measurements.at(-1).rows>0 && window.measurements.at(-1).paint_ms==null);
    if (pending) {
        try {
            await page.waitForFunction(()=>window.measurements.at(-1).paint_ms!=null,null,{timeout:2500});
        } catch (e) {
            if (e.name!=="TimeoutError") throw e;
        }
    }
}

async function inspect(page,index,record=true) {
    const answer=events[index];
    const shown=await page.evaluate(()=>{
        const cells=[...document.querySelectorAll("#rows tr")].map(tr=>[...tr.children].map(td=>td.textContent));
        const first=document.querySelector("#useful span");
        const rect=first?.getBoundingClientRect();
        return {cells,useful:first?.textContent,showing:!!rect && rect.width>0 && rect.height>0 &&
                rect.top>=0 && rect.bottom<=innerHeight,proof:window.measurements.at(-1),
                counters:[...document.querySelectorAll("#facts strong")].map(n=>n.textContent),
                overflow:document.documentElement.scrollWidth-innerWidth,
                status:document.getElementById("status").textContent};
    });
    assert.ok(shown.overflow<=1,"horizontal page overflow");
    assert.equal(shown.cells.length,answer.rows.length);
    for (let i=0;i<answer.rows.length;i++){
        const row=answer.rows[i];
        const qty=!Object.hasOwn(row,"on_hand") ? "Absent" : row.on_hand??"Null";
        assert.deepEqual(shown.cells[i],[row.part,row.label,qty,row.job,String(row.required),
                                      row.decision[0].toUpperCase()+row.decision.slice(1)]);
    }
    assert.equal(shown.counters[0],String(answer.revision??"–"));
    for (const [i,k] of ["covered","short","unknown"].entries()) {
        assert.equal(shown.counters[i+1],String(answer.rows.filter(r=>r.decision===k).length));
    }
    if (index===4) assert.equal(shown.status,"Pending");
    if (index!==9) {
        const focus=answer.rows[answer.page===1 ? 1:0];
        for (const text of [focus.part,focus.label,focus.job,focus.decision,focus.on_hand??"Null",
                            "Rev "+answer.revision]) assert.ok(shown.useful.includes(text));
    }
    if (record) records.push({...shown.proof,displayed:shown.showing});
}

async function start(browser,live,mobile=false) {
    const page=await browser.newPage({viewport:mobile ? {width:390,height:844}:{width:1440,height:960},
                   hasTouch:mobile,reducedMotion:"reduce",serviceWorkers:"block"});
    page.setDefaultTimeout(90000);
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",req=>{
        if (!(req.url().startsWith(config.url)||req.url().startsWith("file:")||req.url().startsWith("data:")))
            errors.push("nonlocal request");
    });
    await page.goto(live ? config.url : config.file,{waitUntil:"load"});
    await ready(page,"fresh",0);
    return page;
}

async function exerciseOffline(browser) {
    const page=await start(browser,false,true);
    try {
        await inspect(page,0,false);
        await cap(page,"phone");
        await page.locator("#steps button").nth(5).tap();
        await ready(page,"recovered",1);
        await inspect(page,5,false);
        await page.locator("#search").fill("J0002");
        await page.locator("#filter").selectOption("covered");
        assert.equal(await page.locator("#rows tr").count(),1);
        await page.locator("#search").fill("does-not-exist");
        assert.ok(await page.locator("#empty").isVisible());
        await page.locator("a[href='#cases']").tap();
        await page.locator("#twins button").nth(1).tap();
        assert.match(await page.locator("#twins h2").innerText(),/J0006/);
        await cap(page,"cases");
        await page.locator("a[href='#results']").tap();
        if (await page.locator("#comparison").isVisible()) {
            const options=await page.locator("#run option").count();
            await page.locator("#run").selectOption(String(options-1));
            assert.equal(await page.locator(".bar").count(),2);
            const optionCount=await page.locator("#event option").count();
            if (optionCount>1) {
                const label=await page.locator("#run option:checked").textContent();
                const seed=Number(label.split(" · seed ").at(-1));
                await page.locator("#event").selectOption({index:1});
                assert.ok((await page.locator("#chart details").textContent()).includes("Order seed "+(seed+2)),
                    "Second operation must use the next order seed");
            }
        }
        await page.locator("#additional details").evaluateAll(nodes=>{
            for (const node of nodes) node.open=true;
        });
        assert.doesNotMatch(await page.locator("#results").innerText(),/NaN|undefined/);
        for (const width of [390,340]) {
            await page.setViewportSize({width,height:844});
            const fits=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
                (document.querySelector("#comparison").hidden ||
                 document.querySelector("#run").getBoundingClientRect().right<=
                    document.querySelector("#comparison").getBoundingClientRect().right));
            assert.ok(fits,"Run selector or result exceeds the "+width+" pixel viewport");
        }
        await page.setViewportSize({width:390,height:844});
        await page.locator("a[href='#replay']").tap();
        assert.equal(await page.locator("#search").inputValue(),"does-not-exist");
        await page.locator("#search").fill("");
        await page.locator("#filter").selectOption("");
        await page.locator("#restart").tap();
        await ready(page,"fresh",2);
    } finally {await page.close();}
}

async function exerciseLive(browser) {
    const page=await start(browser,true);
    try {
        await cap(page,"fresh");
        let stepCount=1;
        await inspect(page,0);
        const supported=await page.evaluate(()=>PerformanceObserver.supportedEntryTypes.includes("element"));
        for (const [n,adapter] of config.formats.entries()) {
            if (n>0) {
                await page.locator("#transport").selectOption(adapter);
                await ready(page,"fresh",stepCount++);
                await inspect(page,0);
            }
            for (let i=1;i<events.length;i++) {
                if (n===0) {
                    await page.locator("#next").focus();
                    await page.keyboard.press("Enter");
                } else await page.locator("#next").click();
                await ready(page,events[i].event,stepCount++);
                await inspect(page,i);
                if (!n && [4,5,9].includes(i)) await cap(page,events[i].event);
            }
        }
        await page.locator("a[href='#results']").click();
        await cap(page,"results");
        await page.locator("a[href='#replay']").click();
        await page.locator("#transport").selectOption("json");
        await ready(page,"fresh",stepCount++);
        await page.locator("#search").fill("0002");
        await page.route("**/event/*/1/json",async route=>{
            const original=await route.fetch();
            const body=await original.json();
            body.base="wrong-base";
            await route.fulfill({response:original,json:body});
        });
        await page.locator("#next").click();
        await page.waitForSelector("[data-checkpoint='invalid']");
        assert.equal(await page.locator("#rows tr").count(),0);
        assert.equal(await page.locator("#search").inputValue(),"0002");
        await cap(page,"invalid");
        await page.unroute("**/event/*/1/json");
        await page.locator("#restart").click();
        await ready(page,"fresh",stepCount++);
        assert.equal(await page.locator("#rows tr").count(),1);
        await page.locator("#search").fill("");
        await inspect(page,0,false);
        return supported;
    } finally {await page.close();}
}

async function repeated(browser) {
    if (!config.pairs.length) return [];
    const page=await start(browser,true);
    try {
        let number=1;
        const trials=[];
        for (const [i,order] of config.pairs.entries()) {
            for (const adapter of order) {
                if (await page.locator("#transport").inputValue()!==adapter)
                    await page.locator("#transport").selectOption(adapter);
                else await page.locator("#restart").click();
                await ready(page,"fresh",number++);
                await inspect(page,0,false);
                const mark=await page.evaluate(()=>window.measurements.at(-1));
                trials.push({pair:i+1,adapter,mark});
            }
        }
        return trials;
    } finally {await page.close();}
}

(async()=>{
    const browser=await chromium.launch({headless:true,timeout:120000,
        args:["--disable-background-networking","--disable-sync","--disable-extensions"]});
    try {
        await exerciseOffline(browser);
        const supported=await exerciseLive(browser);
        const trials=await repeated(browser);
        assert.deepEqual(errors,[]);
        console.log(JSON.stringify({browser:browser.version(),node:process.version,
            playwright:require("playwright/package.json").version,element_timing:supported,
            checks:["phone","touch","keyboard","filter","revocation","wrong-base","retry","table"],
            records,trials}));
    } finally {await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
