"""Token-efficient research desk: deterministic specialist agents first.

The agents consume already-fetched structured payloads. No LLM call is made by
default; this keeps the private dashboard cheap, reproducible, and auditable.
"""
from __future__ import annotations

from datetime import datetime, timezone


def _now():
    return datetime.now(timezone.utc).isoformat()


def quant_agent(analysis: dict) -> dict:
    q = analysis.get("quantMetrics", {}); f = analysis.get("capitalFlow", {})
    pred = analysis.get("prediction", {}); ep = analysis.get("entryPoint", {})
    positives, risks = [], []
    if q.get("sharpeRatio", 0) > 0.5: positives.append("risk-adjusted return positif")
    if f.get("cmf20", 0) > 0.05: positives.append("CMF menunjukkan arus uang masuk")
    if f.get("cmf20", 0) < -0.05: risks.append("CMF menunjukkan arus uang keluar")
    if q.get("var95Pct", 0) > 5: risks.append("VaR harian tinggi")
    if q.get("liquidityScore", 100) < 60: risks.append("likuiditas dan slippage perlu diwaspadai")
    return {"agent":"Quant & Microstructure", "verdict": pred.get("bias", "neutral"), "confidence": float(pred.get("confidence", 50)), "findings": positives, "risks": risks, "levels": {k: ep.get(k) for k in ("entryPrice","stopLoss","target1","target2")}}


def macro_agent(macro: dict, stable: dict | None = None) -> dict:
    risks = []; findings = []
    score = macro.get("macroRiskScore", 50)
    findings.append(macro.get("macroRegime", "REGIME UNKNOWN"))
    findings.extend(macro.get("keyDrivers", [])[:3])
    if stable and stable.get("netMint7dUsd", 0) > 0: findings.append("stablecoin supply mengalami ekspansi 7D")
    if score < 40: risks.append("regime defensif meningkatkan risiko aset beta tinggi")
    return {"agent":"Macro & Capital Flow", "verdict":"risk-on" if score >= 60 else "risk-off" if score < 40 else "selective", "confidence": min(90, 50 + abs(score-50)), "findings":findings, "risks":risks}


def news_agent(news: dict | None) -> dict:
    pulse = (news or {}).get("sentimentPulse", {})
    articles = (news or {}).get("articles", [])
    return {"agent":"News & Web Intelligence", "verdict":pulse.get("label", "NO NEWS"), "confidence":min(90, 45 + len(articles)), "findings":[a.get("title", "") for a in articles[:5]], "risks":["sentimen berita berbasis headline; verifikasi sumber primer"] if articles else ["belum ada berita terverifikasi"]}


def risk_agent(analysis: dict, macro: dict, news: dict | None) -> dict:
    q=analysis.get("quantMetrics", {}); risks=[]
    if q.get("fatTailRisk"): risks.append("distribusi return fat-tail")
    if q.get("maxDrawdownPct", 0) < -20: risks.append("maximum drawdown historis besar")
    if macro.get("macroRiskScore",50) < 40: risks.append("tekanan risk-off makro")
    if not (news or {}).get("articles"): risks.append("cakupan berita kosong")
    return {"agent":"Risk Officer", "verdict":"caution" if risks else "controlled", "confidence":80, "findings":[], "risks":risks}


def run_research_desk(analysis: dict, macro: dict, stable: dict | None, news: dict | None) -> dict:
    reports=[quant_agent(analysis), macro_agent(macro, stable), news_agent(news)]
    reports.append(risk_agent(analysis, macro, news))
    risk=[x for r in reports for x in r["risks"]]
    bullish=sum(r["verdict"] in ("bullish","risk-on") for r in reports)
    bearish=sum(r["verdict"] in ("bearish","risk-off","caution") for r in reports)
    verdict="WATCH" if bullish == bearish else "ACCUMULATE / BULLISH" if bullish > bearish else "DEFENSIVE / BEARISH"
    return {"generatedAt":_now(), "verdict":verdict, "confidence":round(max(35,min(92,50+abs(bullish-bearish)*10-len(risk)*2))), "risks":risk[:8], "reports":reports, "disclaimer":"Riset informasional; bukan nasihat investasi."}
