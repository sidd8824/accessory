const assert = require("node:assert/strict");
const {chromium} = require("playwright-core");
(async () => {
  const browser = await chromium.launch({channel:"chrome"});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    page.setDefaultTimeout(5000);
    await page.goto("http://127.0.0.1:8000/#notes");
    const [title, count] = await page.evaluate(() => {
      const detail = "Thursday at 3 PM";
      const source = {line_ids:[1,2], uncertain:true};
      const questions = [{text:"When is our discussion?",line_ids:[3],uncertain:true}];
      const actions = [{text:"review files",owner:"Nick Hill",deadline:detail,...source}];
      const schedule = [{text:"Nick Hill · review files",when:detail,...source},
        {text:"our discussion",when:"Friday at 4 PM",line_ids:[3,4],uncertain:true}];
      const items = structured({questions,actions,schedule},[1,2,3,4].map(id=>({id,text:"",start_ms:id*1200})));
      saveNote(noteTitle(items), items, "Local voice");
      return [noteTitle(items),reviewGroups(items).size];
    });
    assert.equal(count, 2);
    assert(title.includes("discussion"));
    const click = () => page.locator('#saved .panel[open] button[aria-label="Review both"]').first().click();
    await click();
    await page.fill('#wm-form input[name=subject]',"Nikhil");
    await page.click("#wm-form button[type=submit]");
    let items = await page.evaluate(()=>Recorder.notes()[0].items);
    assert.equal(items[0].detail,"Nikhil · Thursday at 3 PM");
    assert.equal(items[1].text,"Nikhil · review files");
    assert.equal(items.filter(i=>i.uncertain).length,2);
    await click();
    await page.fill('#wm-form input[name=when]',"Friday at 5 PM");
    await page.click("#wm-form button[type=submit]");
    await page.reload();
    items = await page.evaluate(()=>Recorder.notes()[0].items);
    assert.equal(items.filter(i=>i.uncertain).length,0);
    assert.equal(items[2].detail,"Friday at 5 PM");
    assert.equal(items[3].text,"When is our discussion?");
    console.log("Linked task, owner correction, schedule and question review survived reload.");
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
