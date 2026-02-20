#!/bin/bash
cd ~/kraken-trader/backend
python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
try:
    paper = conn.execute('SELECT value FROM paper_balance WHERE id=1').fetchone()
    mode = 'PAPER'; bal = paper[0] if paper else 100
except:
    mode = 'LIVE'; bal = 0
print()
print('=' * 70)
print(f'  KrakenAI | {mode} | Balance: \${bal:.2f}')
print('=' * 70)
pos = conn.execute(\"\"\"SELECT pair,direction,entry_price,stop_loss,take_profit,leverage,size_usd,status,opened_at FROM positions WHERE status IN ('open','pending') ORDER BY opened_at DESC LIMIT 1\"\"\").fetchone()
if pos:
    p,d,e,sl,tp,lv,sz,st,oa = pos
    print(f'  OPEN: {p} {d.upper()} ({st}) Entry:\${e:.2f} SL:\${sl:.2f} TP:\${tp:.2f} {lv}x \${sz:.2f}')
else:
    print('  No open position')
print('-' * 70)
print(f\"  {'Time':<14} {'Pair':<10} {'Dir':<6} {'Entry':>8} {'Close':>8} {'PnL':>8} {'Fees':>6} {'Reason':<18} {'Dur'}\")
print('-' * 70)
trades = conn.execute(\"\"\"SELECT pair,direction,entry_price,close_price,pnl,fees,close_reason,duration_minutes,opened_at FROM trades ORDER BY opened_at DESC LIMIT 15\"\"\").fetchall()
tw=tl=tp_sum=tf=0
for t in trades:
    p,d,e,c,pnl,fees,r,dur,oa = t
    fees=fees or 0; pnl=pnl or 0; tp_sum+=pnl; tf+=fees
    if pnl>0: tw+=1
    elif pnl<0: tl+=1
    ds=f'{dur:.0f}m' if dur and dur<60 else f'{dur/60:.1f}h' if dur else '?'
    ts=oa[5:16].replace('T',' ') if oa else '?'
    print(f'  {ts:<14} {p:<10} {d:<6} \${e:>7.2f} \${c:>7.2f} \${pnl:>+7.2f} \${fees:>5.2f} {(r or \"?\")[:18]:<18} {ds}')
n=len(trades)
print('-' * 70)
wr=f'{(tw/n*100):.0f}%' if n else '0%'
print(f'  {n} trades | {tw}W {tl}L | WR: {wr} | PnL: \${tp_sum:+.2f} | Fees: \${tf:.2f}')
print('=' * 70)
conn.close()
"
