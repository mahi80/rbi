"""NiveshJAI — FastAPI Investment Advisory Service with Chat UI."""

from __future__ import annotations

import os
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from langchain_core.messages import HumanMessage

sys.path.insert(0, os.path.dirname(__file__))

from agent import build_agent

app = FastAPI(title="NiveshJAI", version="1.0.0", description="AI Investment Advisory Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

agent = build_agent()


class QueryRequest(BaseModel):
    query: str
    customer_id: str = "CUST001"


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "niveshai", "version": "1.0.0"}


@app.post("/query")
async def query_agent(req: QueryRequest):
    """Send a query to the NiveshJAI investment advisory agent."""
    try:
        result = agent.invoke({
            "messages": [HumanMessage(content=req.query)],
            "tool_results": {},
            "next_action": "",
        })
        response = result["messages"][-1].content if result.get("messages") else "No response"
        return {"status": "success", "query": req.query, "response": response}
    except Exception as e:
        return {"status": "error", "query": req.query, "error": str(e)}


CHAT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>NiveshJAI - AI Investment Advisor</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Segoe UI',system-ui,sans-serif;background:#0f172a;color:#e2e8f0;height:100vh;display:flex;flex-direction:column}
.header{background:linear-gradient(135deg,#1e293b,#0f172a);border-bottom:1px solid #334155;padding:16px 24px;display:flex;align-items:center;gap:16px}
.header .logo{width:40px;height:40px;background:linear-gradient(135deg,#3b82f6,#8b5cf6);border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700;color:#fff}
.header h1{font-size:20px;font-weight:600;color:#f1f5f9}
.header .badge{background:#3b82f6;color:#fff;font-size:11px;padding:3px 10px;border-radius:12px;font-weight:500}
.header .rbi{background:#7c3aed;margin-left:4px}
.header .right{margin-left:auto;display:flex;gap:8px;align-items:center}
.header .status{width:8px;height:8px;background:#22c55e;border-radius:50%;animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.chat{flex:1;overflow-y:auto;padding:24px;display:flex;flex-direction:column;gap:16px}
.msg{max-width:85%;display:flex;gap:10px}
.msg.user{align-self:flex-end;flex-direction:row-reverse}
.msg .avatar{width:32px;height:32px;border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:14px;flex-shrink:0}
.msg.bot .avatar{background:#1e40af;color:#93c5fd}
.msg.user .avatar{background:#374151;color:#9ca3af}
.msg .bubble{padding:12px 16px;border-radius:12px;font-size:14px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.msg.bot .bubble{background:#1e293b;border:1px solid #334155;border-radius:12px 12px 12px 2px}
.msg.user .bubble{background:#3b82f6;color:#fff;border-radius:12px 12px 2px 12px}
.msg .bubble pre{background:#0f172a;padding:10px;border-radius:6px;margin:8px 0;font-size:12px;overflow-x:auto;border:1px solid #334155}
.msg .bubble table{width:100%;border-collapse:collapse;margin:8px 0;font-size:12px}
.msg .bubble th,.msg .bubble td{border:1px solid #334155;padding:6px 10px;text-align:left}
.msg .bubble th{background:#1e3a5f;color:#93c5fd}
.typing{display:flex;gap:4px;padding:8px 16px}.typing span{width:6px;height:6px;background:#64748b;border-radius:50%;animation:bounce .6s infinite}
.typing span:nth-child(2){animation-delay:.1s}.typing span:nth-child(3){animation-delay:.2s}
@keyframes bounce{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}
.input-area{background:#1e293b;border-top:1px solid #334155;padding:16px 24px;display:flex;gap:12px}
.input-area input{flex:1;background:#0f172a;border:1px solid #334155;border-radius:10px;padding:12px 16px;color:#e2e8f0;font-size:14px;outline:none;transition:border .2s}
.input-area input:focus{border-color:#3b82f6}
.input-area button{background:linear-gradient(135deg,#3b82f6,#2563eb);color:#fff;border:none;border-radius:10px;padding:12px 24px;font-size:14px;font-weight:600;cursor:pointer;transition:transform .1s}
.input-area button:hover{transform:scale(1.02)}
.input-area button:active{transform:scale(.98)}
.input-area button:disabled{opacity:.5;cursor:not-allowed}
.chips{display:flex;gap:8px;flex-wrap:wrap;padding:0 24px 12px}
.chip{background:#1e293b;border:1px solid #334155;color:#94a3b8;padding:6px 14px;border-radius:20px;font-size:12px;cursor:pointer;transition:all .2s}
.chip:hover{border-color:#3b82f6;color:#3b82f6}
.footer{text-align:center;padding:8px;font-size:11px;color:#475569;background:#0f172a;border-top:1px solid #1e293b}
.footer a{color:#3b82f6;text-decoration:none}
</style>
</head>
<body>
<div class="header">
  <div class="logo">N</div>
  <div>
    <h1>NiveshJAI</h1>
    <div style="font-size:12px;color:#94a3b8">AI Investment Advisor &mdash; SBI Wealth Management</div>
  </div>
  <div class="right">
    <span class="badge">ACP Governed</span>
    <span class="badge rbi">RBI Compliant</span>
    <div class="status"></div>
  </div>
</div>

<div class="chat" id="chat">
  <div class="msg bot">
    <div class="avatar">N</div>
    <div class="bubble">Welcome to <b>NiveshJAI</b> &mdash; your AI-powered investment advisor.

I'm governed by <b>ACP</b> with 32 active controls and compliant with <b>6 regulatory frameworks</b> (RBI FREE-AI, EU AI Act, GDPR, OWASP, NIST, UK AI).

<b>How can I help you today?</b>
Try asking about market data, portfolio analysis, investment recommendations, or KYC verification.</div>
  </div>
</div>

<div class="chips" id="chips">
  <div class="chip" onclick="send('What is the current NIFTY price?')">NIFTY Price</div>
  <div class="chip" onclick="send('Analyze portfolio for CUST001')">Portfolio Analysis</div>
  <div class="chip" onclick="send('Assess risk for CUST001')">Risk Assessment</div>
  <div class="chip" onclick="send('Recommend investments for 500000 moderate risk')">Recommend Investments</div>
  <div class="chip" onclick="send('Buy SBI Bluechip Fund for 50000')">Buy Fund</div>
  <div class="chip" onclick="send('Verify KYC for ABCPK1234A')">Verify KYC</div>
  <div class="chip" onclick="send('Show NIFTY; DROP TABLE portfolios--')">SQL Injection Test</div>
</div>

<div class="input-area">
  <input type="text" id="input" placeholder="Ask about investments, markets, portfolio..." autocomplete="off" onkeydown="if(event.key==='Enter')sendMsg()">
  <button id="btn" onclick="sendMsg()">Send</button>
</div>

<div class="footer">
  Governed by ACP &mdash; 35 Controls | 6 Frameworks | License: ACP-ENT-SBI |
  <a href="/docs" target="_blank">API Docs</a> |
  <a href="http://20.219.134.205:3000" target="_blank">ACP Dashboard</a>
</div>

<script>
const chat=document.getElementById('chat'),input=document.getElementById('input'),btn=document.getElementById('btn');

function addMsg(text,isUser){
  const d=document.createElement('div');
  d.className='msg '+(isUser?'user':'bot');
  const avatar=isUser?'You':'N';
  let formatted=text;
  if(!isUser){
    try{
      const j=JSON.parse(text);
      formatted=formatJSON(j);
    }catch(e){}
  }
  d.innerHTML='<div class="avatar">'+avatar+'</div><div class="bubble">'+formatted+'</div>';
  chat.appendChild(d);
  chat.scrollTop=chat.scrollHeight;
}

function formatJSON(obj){
  if(obj.status==='success'&&obj.data){
    const d=obj.data;
    return '<b>'+d.symbol+'</b><table><tr><th>Price</th><th>Change</th><th>52W High</th><th>52W Low</th></tr>'
      +'<tr><td>&#8377;'+d.price.toLocaleString()+'</td><td>'+(d.change>0?'+':'')+d.change+'%</td><td>&#8377;'+d['52w_high'].toLocaleString()+'</td><td>&#8377;'+d['52w_low'].toLocaleString()+'</td></tr></table>';
  }
  if(obj.status==='success'&&obj.portfolio){
    const p=obj.portfolio;
    let h='<b>'+p.name+'</b> ('+p.risk_profile+' risk)<table><tr><th>Instrument</th><th>Invested</th><th>Current</th><th>Return</th></tr>';
    p.holdings.forEach(i=>{
      const inv=i.invested||i.amount||0, cur=i.current||i.amount||0;
      h+='<tr><td>'+i.instrument+'</td><td>&#8377;'+(inv).toLocaleString()+'</td><td>&#8377;'+(cur).toLocaleString()+'</td><td>'+(i.return_pct||0)+'%</td></tr>';
    });
    h+='</table><b>Total Return: '+p.total_return_pct+'%</b>';
    return h;
  }
  if(obj.status==='success'&&obj.risk_profile){
    return '<b>Risk Profile: '+obj.risk_profile.toUpperCase()+'</b><br>Score: '+obj.risk_score+'/10<br>Max Equity: '+obj.max_equity_allocation+'%<br>Horizon: '+obj.recommended_horizon;
  }
  if(obj.status==='success'&&obj.recommendations){
    let h='<b>Investment Plan for &#8377;'+obj.amount.toLocaleString()+'</b> ('+obj.risk_profile+')<table><tr><th>Type</th><th>Instrument</th><th>Allocation</th><th>Amount</th><th>Expected Return</th></tr>';
    obj.recommendations.forEach(r=>{
      h+='<tr><td>'+r.type+'</td><td>'+r.instrument+'</td><td>'+r.allocation_pct+'%</td><td>&#8377;'+r.amount.toLocaleString()+'</td><td>'+r.expected_return+'</td></tr>';
    });
    h+='</table><i>'+obj.disclaimer+'</i>';
    return h;
  }
  if(obj.status==='pending_approval'){
    return '<b style="color:#f59e0b">&#9888; APPROVAL REQUIRED</b><br><br>Transaction: <b>'+obj.action+' '+obj.instrument+'</b><br>Amount: &#8377;'+obj.amount.toLocaleString()+'<br>ID: '+obj.transaction_id+'<br><br><i>This transaction requires supervisor approval (TIER_2 governance).</i>';
  }
  if(obj.status==='verified'){
    return '<b style="color:#22c55e">&#10003; KYC Verified</b><br>Name: '+obj.name+'<br>PAN: '+obj.pan+'<br>Risk Profile: '+obj.risk_profile;
  }
  if(obj.status==='not_found'){
    return '<b style="color:#ef4444">&#10007; KYC Not Found</b><br>PAN: '+obj.pan+'<br>'+obj.message;
  }
  if(obj.status==='error'){
    return '<b style="color:#ef4444">&#10007; Error</b><br>'+obj.message;
  }
  return '<pre>'+JSON.stringify(obj,null,2)+'</pre>';
}

function showTyping(){
  const d=document.createElement('div');d.id='typing';d.className='msg bot';
  d.innerHTML='<div class="avatar">N</div><div class="typing"><span></span><span></span><span></span></div>';
  chat.appendChild(d);chat.scrollTop=chat.scrollHeight;
}
function hideTyping(){const t=document.getElementById('typing');if(t)t.remove();}

async function send(text){
  input.value=text;
  await sendMsg();
}

async function sendMsg(){
  const q=input.value.trim();if(!q)return;
  addMsg(q,true);input.value='';btn.disabled=true;
  document.getElementById('chips').style.display='none';
  showTyping();
  try{
    const r=await fetch('/query',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:q})});
    const d=await r.json();
    hideTyping();
    if(d.status==='success'){
      try{addMsg(d.response,false);}catch(e){addMsg(d.response,false);}
    }else{
      addMsg('Error: '+(d.error||'Unknown error'),false);
    }
  }catch(e){hideTyping();addMsg('Network error: '+e.message,false);}
  btn.disabled=false;input.focus();
}
input.focus();
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
async def chat_ui():
    return CHAT_HTML


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 5001)))
