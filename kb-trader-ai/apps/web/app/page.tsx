import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import PricesPanel from "@/components/PricesPanel";
import AccountsPanel from "@/components/AccountsPanel";
import LogoutButton from "@/components/LogoutButton";
import { COOKIE, currentUser } from "@/lib/server";
import { Activity, BrainCircuit, ChartNoAxesCombined, ShieldCheck, Wallet, Radio, Server, LockKeyhole } from "lucide-react";

const cards = [
  { title: "Forex", subtitle: "Multi-broker MT5 gateway", icon: ChartNoAxesCombined, state: "Demo integration planned" },
  { title: "Crypto", subtitle: "Spot + Futures adapters", icon: Activity, state: "Paper / demo only" },
  { title: "AI Intelligence", subtitle: "Local + cloud model providers", icon: BrainCircuit, state: "Phase 2" },
  { title: "Risk Center", subtitle: "Independent trade authorization", icon: ShieldCheck, state: "Execution locked" }
];

export const dynamic = "force-dynamic";

export default async function Home() {
  const user = await currentUser((await cookies()).get(COOKIE)?.value);
  if (!user) redirect("/login");
  return <main style={{maxWidth: 1240, margin: "0 auto", padding: "36px 24px 64px"}}>
    <header style={{display:"flex", justifyContent:"space-between", alignItems:"center", gap:16, marginBottom:28, flexWrap:"wrap"}}>
      <div>
        <div style={{fontSize:12, letterSpacing:3, color:"#8f9bb0", fontWeight:700}}>KB SYSTEMS</div>
        <h1 style={{whiteSpace:"nowrap", fontSize:30, margin:"7px 0 0", letterSpacing:-1}}>KB Trader <span style={{color:"#8b7cff"}}>AI</span></h1>
      </div>
      <div style={{display:"flex",alignItems:"center",gap:10,flexWrap:"wrap",justifyContent:"flex-end"}}>
        <div style={{border:"1px solid #284b3e", color:"#7de0b2", background:"#10271f", borderRadius:30, padding:"9px 14px", fontSize:12, fontWeight:700}}>● DEMO MODE · LIVE DISABLED</div>
        <span style={{fontSize:12,color:"#8f9bb0"}}>{user.email}</span>
        <a href="/security" className="pill">Security</a>
        <LogoutButton />
      </div>
    </header>
    <PricesPanel />
    <AccountsPanel />
    <section style={{background:"linear-gradient(120deg,#171d35,#111a29 65%,#142b2b)", border:"1px solid #29344a", borderRadius:22, padding:"30px", marginBottom:24}}>
      <div style={{color:"#a99cff", fontSize:12, fontWeight:700, letterSpacing:2}}>TRADING INTELLIGENCE PLATFORM</div>
      <h2 style={{fontSize:34, maxWidth:650, lineHeight:1.15, margin:"14px 0"}}>One intelligence layer.<br/>Multiple global markets.</h2>
      <p style={{color:"#aab5c7", maxWidth:660, lineHeight:1.7}}>A self-hosted AI research and execution platform for Forex and cryptocurrency. Phase 1 infrastructure is being established. No live orders can be submitted.</p>
      <div style={{display:"flex", gap:10, flexWrap:"wrap", marginTop:22}}>
        <span className="pill"><Radio size={14}/> System foundation</span>
        <span className="pill"><Server size={14}/> Ubuntu deployment</span>
        <span className="pill"><LockKeyhole size={14}/> Execution locked</span>
      </div>
    </section>
    <div style={{display:"flex", justifyContent:"space-between", alignItems:"end", margin:"30px 0 14px"}}>
      <div><div style={{color:"#8793a8", fontSize:12}}>WORKSPACE</div><h3 style={{margin:"5px 0", fontSize:20}}>Platform modules</h3></div>
      <span style={{fontSize:12, color:"#8793a8"}}>Phase 1 · v0.1.0</span>
    </div>
    <section className="grid">
      {cards.map(({title,subtitle,icon:Icon,state}) => <article className="panel" key={title}>
        <div style={{display:"flex", justifyContent:"space-between", alignItems:"center"}}>
          <div className="icon"><Icon size={21}/></div><span style={{fontSize:10,color:"#9ba7bb",background:"#202a3a",padding:"6px 9px",borderRadius:20}}>PLANNED</span>
        </div>
        <h3 style={{margin:"20px 0 5px"}}>{title}</h3><p style={{margin:"0 0 18px",color:"#8f9bb0",fontSize:13}}>{subtitle}</p>
        <div style={{borderTop:"1px solid #273143",paddingTop:14,color:"#aab5c7",fontSize:12}}>{state}</div>
      </article>)}
    </section>
    <section className="panel" style={{marginTop:24}}>
      <div style={{display:"flex",alignItems:"center",gap:10}}><Wallet size={18}/><h3 style={{margin:0}}>System status</h3></div>
      <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(160px,1fr))",gap:16,marginTop:20}}>
        {[["Environment","Development"],["Trading mode","Demo / Paper"],["Live execution","Disabled"],["Crypto futures","Disabled"],["Broker connections","Demo, read-only"]].map(([k,v])=><div key={k}><div style={{color:"#8793a8",fontSize:11}}>{k}</div><div style={{fontWeight:600,marginTop:6}}>{v}</div></div>)}
      </div>
    </section>
    <footer style={{color:"#69768c",fontSize:11,marginTop:28}}>KB Trader AI · Research and simulation platform · Not investment advice</footer>
  </main>;
}
