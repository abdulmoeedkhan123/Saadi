(() => {
  const $ = (selector, root=document) => root.querySelector(selector);
  const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
  const notice = $("#notice");
  const csrf = () => {
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  };
  const showNotice = (message, error=false) => {
    notice.textContent = message;
    notice.className = "notice show " + (error ? "error" : "success");
  };
  const api = async (url, options={}) => {
    const headers = {...(options.headers || {})};
    if (options.method && options.method !== "GET") {
      headers["Content-Type"] = "application/json";
      headers["X-CSRFToken"] = csrf();
    }
    const response = await fetch(url, {...options, headers, credentials:"same-origin"});
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) {
      const detail = data.detail || Object.entries(data.errors || {}).map(([k,v]) => k + ": " + (Array.isArray(v) ? v.join(", ") : JSON.stringify(v))).join("; ");
      throw new Error(detail || "Request failed (" + response.status + ")");
    }
    return data;
  };
  const cell = (row, value) => { const td=document.createElement("td"); td.textContent=value == null ? "" : String(value); row.appendChild(td); };
  const renderTable = (target, rows, keys) => {
    const root = $(target); root.replaceChildren();
    if (!rows || !rows.length) { const p=document.createElement("p"); p.className="hint"; p.textContent="No records yet."; root.appendChild(p); return; }
    const table=document.createElement("table"), head=document.createElement("thead"), hr=document.createElement("tr");
    keys.forEach(key => cell(hr,key.replaceAll("_"," "))); head.appendChild(hr); table.appendChild(head);
    const body=document.createElement("tbody");
    rows.slice(0,50).forEach(item => { const tr=document.createElement("tr"); keys.forEach(key=>cell(tr,item[key])); body.appendChild(tr); });
    table.appendChild(body); root.appendChild(table);
  };
  const collections = {
    fields:{url:"/api/v1/agriculture/fields/",keys:["id","code","name","area","area_unit","location"]},
    crops:{url:"/api/v1/agriculture/crops/",keys:["id","name_en","name_ur"]},
    seasons:{url:"/api/v1/agriculture/seasons/",keys:["id","field_code","crop_name","season_name","planted_area","status","expected_harvest_date"]},
    activities:{url:"/api/v1/agriculture/activities/",keys:["id","season_id","activity_type","activity_date","inventory_item_id","quantity","description"]},
    harvests:{url:"/api/v1/agriculture/harvests/",keys:["id","season_id","harvest_date","quantity_kg","grade"]},
    batches:{url:"/api/v1/silage/batches/",keys:["id","batch_code","production_date","input_weight_kg","bale_count","bales_available","bale_weight_kg"]},
    sales:{url:"/api/v1/silage/sales/",keys:["id","customer_name","sale_date","total","total_paid","amount_due","payment_status"]},
    animals:{url:"/api/v1/livestock/animals/",keys:["id","tag_number","species","breed","purchase_price","latest_weight_kg","payment_status"]},
    feed:{url:"/api/v1/livestock/feed-events/",keys:["id","animal_id","feed_item_name","feed_date","quantity"]},
    items:{url:"/api/v1/inventory/items/",keys:["id","sku","name_en","category","unit","current_stock","reorder_level"]},
    employees:{url:"/api/v1/workforce/employees/",keys:["id","employee_code","name_en","role","pay_type","agreed_pay","status"]},
    "meat-batches":{url:"/api/v1/meat/processing-batches/",keys:["id","batch_code","animal_tag","processing_date","live_weight_kg","carcass_weight_kg","meat_output_kg","meat_available_kg"]},
    "meat-sales":{url:"/api/v1/meat/sales/",keys:["id","customer_name","sale_date","total","total_paid","amount_due","payment_status"]},
    machines:{url:"/api/v1/machinery/",keys:["id","asset_code","name","machine_type","make_model","is_active"]},
    "machine-usage":{url:"/api/v1/machinery/usage/",keys:["id","machine_name","usage_date","hours","operator","activity"]},
    "machine-fuel":{url:"/api/v1/machinery/fuel/",keys:["id","machine_name","fuel_item","fuel_date","quantity"]},
    "machine-repairs":{url:"/api/v1/machinery/repairs/",keys:["id","machine_name","repair_date","description","downtime_hours","expense_id"]},
    suppliers:{url:"/api/v1/suppliers/",keys:["id","name_en","phone","is_active"]},
    customers:{url:"/api/v1/customers/",keys:["id","name_en","phone","is_active"]},
    purchases:{url:"/api/v1/purchases/",keys:["id","supplier_name","purchase_date","total","total_paid","amount_due","payment_status"]},
    "payroll-periods":{url:"/api/v1/workforce/payroll-periods/",keys:["id","start_date","end_date","pay_date","record_count","paid_count","outstanding_total","is_closed"]},
    attendance:{url:"/api/v1/workforce/attendance/",keys:["id","employee_code","work_date","status","check_in","check_out","worker_confirmed","manager_note"]}
  };
  async function loadCollection(name) {
    const config=collections[name]; if(!config) return [];
    const payload=await api(config.url);
    const rows=payload.results || [];
    renderTable("#list-"+name,rows,config.keys);
    return rows;
  }
  async function refresh() {
    for (const name of Object.keys(collections)) {
      try { await loadCollection(name); } catch (error) {
        const root=$("#list-"+name); if(root){root.textContent=error.message;}
      }
    }
    const counts=[["fields","metric-fields"],["seasons","metric-seasons"],["batches","metric-batches"],["animals","metric-animals"],["items","metric-items"]];
    for (const [name,id] of counts) {
      try { const data=await api(collections[name].url); $("#"+id).textContent=(data.results||[]).length; }
      catch (_) { $("#"+id).textContent="—"; }
    }
  }
  const numberFields=new Set(["area","planted_area","quantity","quantity_kg","input_weight_kg","bale_weight_kg","bale_count","customer_id","field_id","crop_id","season_id","inventory_item_id","animal_id","feed_item_id","supplier_id","purchase_price","weight_kg","unit_price","reorder_level","agreed_pay","item_id","unit_cost","live_weight_kg","carcass_weight_kg","meat_output_kg","byproduct_weight_kg","quantity_kg","unit_price_per_kg","hours","downtime_hours","field_activity_id","expense_id"]);
  const optionalFields=new Set(["location","name_ur","planting_date","expected_harvest_date","inventory_item_id","quantity","birth_date","breed","notes","recorded_date","feed_date","production_date","sale_date","activity_date","harvest_date","source_season_id","processing_date","fuel_date","usage_date","repair_date","purchase_date","byproduct_weight_kg","expense_id","supplier_id"]);
  const serialize=form => {
    const payload={};
    new FormData(form).forEach((value,key) => {
      if(value === "" && optionalFields.has(key)) return;
      if(value === "") return;
      payload[key]=numberFields.has(key) ? Number(value) : value;
    });
    return payload;
  };
  $$(".module-form[data-endpoint]").forEach(form => form.addEventListener("submit", async event => {
    event.preventDefault();
    const button=$("button[type=submit]",form) || $("button.primary",form);
    button.disabled=true;
    try {
      const payload=serialize(form);
      if(form.dataset.endpoint.endsWith("/silage/sales/")) {
        payload.lines=[{batch_id:payload.batch_id,bale_count:payload.bale_count,unit_price:payload.unit_price}];
        delete payload.batch_id; delete payload.bale_count; delete payload.unit_price;
      }
      if(form.dataset.endpoint.endsWith("/meat/sales/")) {
        payload.lines=[{batch_id:payload.batch_id,quantity_kg:payload.quantity_kg,unit_price_per_kg:payload.unit_price_per_kg}];
        delete payload.batch_id; delete payload.quantity_kg; delete payload.unit_price_per_kg;
      }
      if(form.dataset.endpoint.endsWith("/purchases/")) {
        payload.lines=[{item_id:payload.item_id,quantity:payload.quantity,unit_cost:payload.unit_cost}];
        delete payload.item_id; delete payload.quantity; delete payload.unit_cost;
      }
      await api(form.dataset.endpoint,{method:"POST",body:JSON.stringify(payload)});
      form.reset(); showNotice("Record saved successfully.");
      if(form.dataset.list) await loadCollection(form.dataset.list);
      await refreshMetrics();
    } catch(error) { showNotice(error.message,true); }
    finally { button.disabled=false; }
  }));
  async function refreshMetrics() {
    try {
      const summary=await api("/api/v1/operations/summary/");
      const counts=summary.counts || {};
      $("#metric-fields").textContent=counts.active_fields ?? "—";
      $("#metric-seasons").textContent=counts.crop_seasons ?? "—";
      $("#metric-batches").textContent=counts.silage_batches ?? "—";
      $("#metric-animals").textContent=counts.active_animals ?? "—";
      $("#metric-items").textContent=counts.inventory_items ?? "—";
      const stock=$("#low-stock-alerts"); stock.replaceChildren();
      if(!(summary.low_stock_items||[]).length) stock.textContent="No items at or below reorder level.";
      else (summary.low_stock_items||[]).forEach(item=>{const p=document.createElement("p");p.textContent=item.sku+" · "+item.name_en+": "+item.current_stock+" "+item.unit+" (reorder "+item.reorder_level+")";stock.appendChild(p);});
      const harvest=$("#upcoming-harvests"); harvest.replaceChildren();
      if(!(summary.upcoming_harvests_30_days||[]).length) harvest.textContent="No harvests scheduled in the next 30 days.";
      else (summary.upcoming_harvests_30_days||[]).forEach(item=>{const p=document.createElement("p");p.textContent=item.expected_harvest_date+" · "+item.field__code+" · "+item.crop__name_en+" ("+item.season_name+")";harvest.appendChild(p);});
    } catch(error) { showNotice(error.message,true); }
  }
  $("#silage-payment-form").addEventListener("submit",async event=>{
    event.preventDefault(); const form=event.currentTarget, data=serialize(form), saleId=data.sale_id;
    const button=$("button",form); button.disabled=true;
    try { delete data.sale_id; await api("/api/v1/silage/sales/"+saleId+"/payments/",{method:"POST",body:JSON.stringify(data)}); form.reset(); showNotice("Silage customer receipt recorded."); await loadCollection("sales"); }
    catch(error){showNotice(error.message,true);} finally{button.disabled=false;}
  });
  $("#attendance-form").addEventListener("submit",async event=>{
    event.preventDefault(); const form=event.currentTarget, data=serialize(form), button=$("button",form); button.disabled=true;
    try { await api("/api/v1/workforce/attendance/",{method:"POST",body:JSON.stringify(data)}); showNotice("Attendance recorded."); }
    catch(error){showNotice(error.message,true);} finally{button.disabled=false;}
  });
  $("#meat-payment-form").addEventListener("submit",async event=>{
    event.preventDefault(); const form=event.currentTarget, data=serialize(form), saleId=data.sale_id;
    const button=$("button",form); button.disabled=true;
    try { delete data.sale_id; await api("/api/v1/meat/sales/"+saleId+"/payments/",{method:"POST",body:JSON.stringify(data)}); form.reset(); showNotice("Customer receipt recorded."); await loadCollection("meat-sales"); }
    catch(error){showNotice(error.message,true);} finally{button.disabled=false;}
  });
  $("#payroll-record-form input[name=period_id]").addEventListener("change",async event=>{
    if(!event.target.value) return;
    try {await loadPayrollRecords(event.target.value);} catch(error){showNotice(error.message,true);}
  });
  const loadPayrollRecords=async periodId=>{
    const data=await api("/api/v1/workforce/payroll-periods/"+periodId+"/records/");
    renderTable("#list-payroll-records",data.results||[],["id","employee_code","employee_name","payable_days","gross_pay","approved_deductions","bonus","net_pay","amount_paid","amount_due","status"]);
  };
  $("#purchase-payment-form").addEventListener("submit",async event=>{
    event.preventDefault();const form=event.currentTarget,data=serialize(form),purchaseId=data.purchase_id,button=$("button",form);button.disabled=true;
    try {delete data.purchase_id;await api("/api/v1/purchases/"+purchaseId+"/payments/",{method:"POST",body:JSON.stringify(data)});form.reset();showNotice("Supplier payment recorded.");await loadCollection("purchases");}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
  $("#animal-payment-form").addEventListener("submit",async event=>{
    event.preventDefault();const form=event.currentTarget,data=serialize(form),purchaseId=data.purchase_id,button=$("button",form);button.disabled=true;
    try {delete data.purchase_id;await api("/api/v1/livestock/animals/purchases/"+purchaseId+"/payments/",{method:"POST",body:JSON.stringify(data)});form.reset();showNotice("Animal purchase payment recorded.");await loadCollection("animals");}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
    $("#payroll-record-form").addEventListener("submit",async event=>{
    event.preventDefault(); const form=event.currentTarget,data=serialize(form),periodId=data.period_id,button=$("button",form);button.disabled=true;
    try {delete data.period_id;await api("/api/v1/workforce/payroll-periods/"+periodId+"/records/",{method:"POST",body:JSON.stringify(data)});form.reset();showNotice("Payroll draft created.");await loadCollection("payroll-periods");await loadPayrollRecords(periodId);}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
  $("#payroll-approve-form").addEventListener("submit",async event=>{
    event.preventDefault();const form=event.currentTarget,data=serialize(form),button=$("button",form);button.disabled=true;
    try {await api("/api/v1/workforce/payroll-records/"+data.record_id+"/approve/",{method:"POST",body:JSON.stringify({})});showNotice("Payroll record approved.");}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
  $("#payroll-payment-form").addEventListener("submit",async event=>{
    event.preventDefault();const form=event.currentTarget,data=serialize(form),recordId=data.record_id,button=$("button",form);button.disabled=true;
    try {delete data.record_id;await api("/api/v1/workforce/payroll-records/"+recordId+"/payments/",{method:"POST",body:JSON.stringify(data)});form.reset();showNotice("Payroll payment posted to cashbook and employee ledger.");await loadCollection("payroll-periods");}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
  $("#payroll-close-form").addEventListener("submit",async event=>{
    event.preventDefault();const form=event.currentTarget,data=serialize(form),button=$("button",form);button.disabled=true;
    try {await api("/api/v1/workforce/payroll-periods/"+data.period_id+"/close/",{method:"POST",body:JSON.stringify({})});showNotice("Payroll period closed.");await loadCollection("payroll-periods");}
    catch(error){showNotice(error.message,true);}finally{button.disabled=false;}
  });
    $("#weight-form").addEventListener("submit",async event=>{
    event.preventDefault(); const form=event.currentTarget, data=serialize(form), animalId=data.animal_id;
    const button=$("button",form); button.disabled=true;
    try { delete data.animal_id; await api("/api/v1/livestock/animals/"+animalId+"/weights/",{method:"POST",body:JSON.stringify(data)}); form.reset(); showNotice("Animal weight saved."); await loadCollection("animals"); }
    catch(error){showNotice(error.message,true);} finally{button.disabled=false;}
  });
  $$(".tab").forEach(button=>button.addEventListener("click",()=>{
    $$(".tab").forEach(item=>item.classList.toggle("active",item===button));
    $$(".panel").forEach(panel=>panel.classList.toggle("active",panel.id===button.dataset.panel));
  }));
  const setLanguage=language=>{
    document.documentElement.lang=language; document.documentElement.dir=language==="ur"?"rtl":"ltr";
    $$("[data-en][data-ur]").forEach(node=>{node.textContent=node.dataset[language];});
    $("#lang-en").classList.toggle("active",language==="en"); $("#lang-ur").classList.toggle("active",language==="ur");
  };
  $("#lang-en").addEventListener("click",()=>setLanguage("en"));
  $("#lang-ur").addEventListener("click",()=>setLanguage("ur"));
  refresh();
  refreshMetrics();
})();
