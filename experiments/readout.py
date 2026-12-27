"""Intent-to-treat analysis for randomized night free-delivery experiment."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, ttest_ind
ROOT=Path(__file__).resolve().parents[1]
LAUNCH=pd.Timestamp('2026-09-28')
BOOTSTRAPS=2000
SEED=20261223

def bootstrap_diff(t, c, rng, n=BOOTSTRAPS):
    diffs=np.empty(n)
    for i in range(n):
        diffs[i]=rng.choice(t,len(t),replace=True).mean()-rng.choice(c,len(c),replace=True).mean()
    return [float(x) for x in np.quantile(diffs,[.025,.975])]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-dir',type=Path,default=ROOT)
    p.add_argument('--output-dir',type=Path,default=ROOT/'outputs'/'experiment')
    p.add_argument('--bootstraps',type=int,default=BOOTSTRAPS)
    a=p.parse_args(); rng=np.random.default_rng(SEED)
    sys.path.insert(0,str(a.data_dir.resolve())); import analyze
    costs=json.loads((a.data_dir/'cost_sheet.json').read_text(encoding='utf-8'))
    goods_margin_rate=costs['gross_margin_on_goods']
    db=analyze.build_database(a.data_dir)
    try: orders=pd.read_sql_query('SELECT * FROM orders',db)
    finally: db.close()
    orders['placed_ist']=pd.to_datetime(orders.placed_ist)
    assignment=pd.read_csv(a.data_dir/'experiment_assignment.csv',parse_dates=['assigned_at'])
    customers=pd.read_csv(a.data_dir/'customers.csv',parse_dates=['signup_date'])
    if assignment.customer_id.duplicated().any(): raise ValueError('Duplicate experiment assignments')
    users=assignment.merge(customers,on='customer_id',validate='one_to_one')
    since=orders[(orders.placed_ist>=LAUNCH)&(orders.period=='night')].copy()
    since['variable_margin']=since['variable_margin']-goods_margin_rate*since['refund_gmv']
    day_since=orders[(orders.placed_ist>=LAUNCH)&(orders.period=='day')]
    pre=orders[orders.placed_ist<LAUNCH]
    agg=since.groupby('customer_id').agg(night_orders=('order_id','size'),gmv=('gmv','sum'),refunds=('refund_gmv','sum'),variable_margin=('variable_margin','sum'))
    users=users.join(agg,on='customer_id')
    cols=['night_orders','gmv','refunds','variable_margin']
    users[cols]=users[cols].fillna(0); users['night_orders']=users.night_orders.astype(int)
    day_agg=day_since.groupby('customer_id').agg(day_orders=('order_id','size'))
    users=users.join(day_agg,on='customer_id'); users['day_orders']=users.day_orders.fillna(0).astype(int)
    users['converted']=(users.night_orders>0).astype(int)
    preagg=pre.groupby('customer_id').agg(pre_orders=('order_id','size'))
    pre_dayagg=pre[pre.period=='day'].groupby('customer_id').agg(pre_day_orders=('order_id','size'))
    users=users.join(preagg,on='customer_id').join(pre_dayagg,on='customer_id')
    users[['pre_orders','pre_day_orders']]=users[['pre_orders','pre_day_orders']].fillna(0)
    groups={name:g.copy() for name,g in users.groupby('experiment_group')}
    control=groups['control']; treat=groups['free_delivery']
    def calc(g,metric):
        if metric=='conversion_pct': return float(g.converted.mean()*100)
        if metric=='orders_per_user': return float(g.night_orders.mean())
        if metric=='aov_per_order': return float(g.gmv.sum()/g.night_orders.sum()) if g.night_orders.sum() else 0.0
        if metric=='gmv_per_user': return float(g.gmv.mean())
        if metric=='variable_margin_per_user': return float(g.variable_margin.mean())
    effects=[]
    for metric,col in [('conversion_pct','converted'),('orders_per_user','night_orders'),('gmv_per_user','gmv'),('variable_margin_per_user','variable_margin')]:
        t=treat[col].to_numpy(float); c=control[col].to_numpy(float)
        if metric=='conversion_pct': t=t*100; c=c*100
        lo,hi=bootstrap_diff(t,c,rng,a.bootstraps)
        effects.append(dict(metric=metric,control=calc(control,metric),free_delivery=calc(treat,metric),difference_free_minus_control=calc(treat,metric)-calc(control,metric),ci95_low=lo,ci95_high=hi,welch_p_value=float(ttest_ind(t,c,equal_var=False).pvalue),ci_excludes_zero=bool(lo>0 or hi<0)))
    day_t=treat.day_orders.to_numpy(float); day_c=control.day_orders.to_numpy(float)
    day_lo,day_hi=bootstrap_diff(day_t,day_c,rng,a.bootstraps)
    effects.append(dict(metric='day_orders_per_user',control=float(day_c.mean()),free_delivery=float(day_t.mean()),difference_free_minus_control=float(day_t.mean()-day_c.mean()),ci95_low=day_lo,ci95_high=day_hi,welch_p_value=float(ttest_ind(day_t,day_c,equal_var=False).pvalue),ci_excludes_zero=bool(day_lo>0 or day_hi<0)))
    vals=[]
    for g in [treat,control]:
        sums=g.gmv.to_numpy(float); counts=g.night_orders.to_numpy(float); draws=[]
        for _ in range(a.bootstraps):
            ix=rng.integers(0,len(g),len(g)); draws.append(sums[ix].sum()/max(1,counts[ix].sum()))
        vals.append(np.asarray(draws))
    diff=calc(treat,'aov_per_order')-calc(control,'aov_per_order'); ci=np.quantile(vals[0]-vals[1],[.025,.975])
    effects.append(dict(metric='aov_per_order',control=calc(control,'aov_per_order'),free_delivery=calc(treat,'aov_per_order'),difference_free_minus_control=diff,ci95_low=float(ci[0]),ci95_high=float(ci[1]),welch_p_value=None,ci_excludes_zero=bool(ci[0]>0 or ci[1]<0)))
    city=pd.crosstab(users.city,users.experiment_group); chi2,city_p,_,_=chi2_contingency(city)
    balance=[]
    for col in ['pre_orders','pre_day_orders']:
        t=treat[col].to_numpy(float); c=control[col].to_numpy(float); sd=np.sqrt((t.var(ddof=1)+c.var(ddof=1))/2)
        balance.append(dict(metric=col,control_mean=float(c.mean()),free_delivery_mean=float(t.mean()),standardized_mean_difference=float((t.mean()-c.mean())/sd) if sd else 0.0,welch_p_value=float(ttest_ind(t,c,equal_var=False).pvalue)))
    randomization=dict(group_sizes={k:len(v) for k,v in groups.items()},free_delivery_share=float(len(treat)/len(users)),city_balance_chi_square_p_value=float(city_p),city_counts=city.to_dict(),pre_period_behavior=balance,interpretation='Balance checks are diagnostics and do not prove random assignment. Confirm the assignment mechanism with the experiment brief.')
    since['week']=((since.placed_ist.dt.normalize()-LAUNCH).dt.days//7+1).astype(int)
    wc=since.groupby(['customer_id','week']).agg(night_orders=('order_id','size'),gmv=('gmv','sum'),variable_margin=('variable_margin','sum')).reset_index()
    weeks=pd.MultiIndex.from_product([users.customer_id,range(1,9)],names=['customer_id','week'])
    week_frame=pd.DataFrame({'week':range(1,9)})
    weekly=users[['customer_id','experiment_group']].merge(week_frame,how='cross').merge(wc,on=['customer_id','week'],how='left')
    weekly[['night_orders','gmv','variable_margin']]=weekly[['night_orders','gmv','variable_margin']].fillna(0)
    rows=[]
    for w,frame in weekly.groupby('week'):
        r={'week':int(w)}
        for group in ['control','free_delivery']:
            g=frame[frame.experiment_group==group]; r[group+'_assigned_users']=len(g); r[group+'_conversion_pct']=float((g.night_orders>0).mean()*100); r[group+'_orders_per_user']=float(g.night_orders.mean()); r[group+'_aov']=float(g.gmv.sum()/g.night_orders.sum()) if g.night_orders.sum() else 0; r[group+'_variable_margin_per_user']=float(g.variable_margin.mean())
        r['orders_per_user_lift_pct']=float((r['free_delivery_orders_per_user']/r['control_orders_per_user']-1)*100) if r['control_orders_per_user'] else None; rows.append(r)
    weekly_out=pd.DataFrame(rows)
    weekly_matrix=weekly.pivot(index='customer_id',columns='week',values='night_orders').reindex(columns=range(1,9))
    tmat=weekly_matrix.loc[treat.customer_id].to_numpy(float)
    cmat=weekly_matrix.loc[control.customer_id].to_numpy(float)
    week_axis=np.arange(1,9,dtype=float)
    observed_slope=float(np.polyfit(week_axis,tmat.mean(axis=0)-cmat.mean(axis=0),1)[0])
    slope_draws=np.empty(a.bootstraps)
    for i in range(a.bootstraps):
        ti=rng.integers(0,len(tmat),len(tmat)); ci=rng.integers(0,len(cmat),len(cmat))
        slope_draws[i]=np.polyfit(week_axis,tmat[ti].mean(axis=0)-cmat[ci].mean(axis=0),1)[0]
    slope_ci=np.quantile(slope_draws,[.025,.975])
    novelty_trend=dict(outcome='night orders per assigned user',weekly_treatment_effect_slope_orders_per_user_per_week=observed_slope,ci95_low=float(slope_ci[0]),ci95_high=float(slope_ci[1]),ci_excludes_zero=bool(slope_ci[0]>0 or slope_ci[1]<0),method='user-cluster bootstrap; resamples each assigned user with their full eight-week outcome history')
    calpath=a.data_dir/'experiments'/'calendar_matrix.csv'; cal=pd.read_csv(calpath) if calpath.exists() else pd.DataFrame()
    cal_summary=[]
    if len(cal):
        cal['date']=pd.to_datetime(cal.date); c=cal[(cal.date>=LAUNCH)&(cal.date<pd.Timestamp('2026-11-23'))]
        cal_summary=c.groupby('city').agg(weekend_city_days=('is_weekend','sum'),public_holiday_city_days=('is_public_holiday','sum')).reset_index().to_dict('records')
        for row in rows:
            start=LAUNCH+pd.Timedelta(days=7*(row['week']-1)); stop=start+pd.Timedelta(days=7)
            cw=c[(c.date>=start)&(c.date<stop)]
            row['week_start']=start.strftime('%Y-%m-%d')
            row['weekend_city_days']=int(cw.is_weekend.sum())
            row['public_holiday_city_days']=int(cw.is_public_holiday.sum())
            row['holiday_names']='; '.join(sorted(x for x in cw.holiday_name.dropna().unique() if x))
        weekly_out=pd.DataFrame(rows)
    a.output_dir.mkdir(parents=True,exist_ok=True)
    users.to_csv(a.output_dir/'user_level_outcomes.csv',index=False)
    pd.DataFrame(effects).to_csv(a.output_dir/'treatment_effects.csv',index=False)
    weekly_out.to_csv(a.output_dir/'weekly_novelty.csv',index=False)
    (a.output_dir/'randomization_checks.json').write_text(json.dumps(randomization,indent=2),encoding='utf-8')
    report=dict(design='Intent-to-treat; assigned customer is analysis unit; users with zero orders retained',launch_window=['2026-09-28','2026-11-22'],assignment_counts=randomization['group_sizes'],effects=effects,randomization_checks=randomization,novelty_trend=novelty_trend,calendar_days_by_city=cal_summary,fixed_cost_note='Night store costs are common shared operating costs, so they are not assigned to experiment arms. Treatment margin is variable contribution per assigned user. Show total night store costs separately for business economics.',refund_assumption='Refunded GMV reverses the goods-margin component at the rate in cost_sheet.json; rider, packaging, and recorded delivery-fee amounts remain charged to the order.',daytime_spillover_note='day_orders_per_user is an intent-to-treat comparison of randomized groups and measures any offer effect on daytime order frequency.',caveats=['A nonsignificant result is not proof of no effect.','Weekly rates are descriptive novelty diagnostics, not eight separate confirmatory tests.','AOV is conditional on placing an order and can be affected by treatment-induced changes in who orders.'])
    (a.output_dir/'experiment_readout.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    day_effect=next(row for row in effects if row['metric']=='day_orders_per_user')
    daytime_md='\n'.join([
        '# Randomized daytime spillover',
        '',
        'This intent-to-treat comparison tests whether night free-delivery assignment changed delivered daytime order frequency. All assigned users remain in their assigned group, including users with no orders.',
        '',
        '| Group | Day orders per assigned user | Difference | 95% bootstrap CI | Welch p-value |',
        '|---|---:|---:|---:|---:|',
        f"| Control | {day_effect['control']:.4f} | — | — | — |",
        f"| Free delivery | {day_effect['free_delivery']:.4f} | {day_effect['difference_free_minus_control']:+.4f} | [{day_effect['ci95_low']:+.4f}, {day_effect['ci95_high']:+.4f}] | {day_effect['welch_p_value']:.4g} |",
        '',
        'Interpretation: this estimates an assignment effect on daytime orders. It is distinct from comparing customers who chose to place night orders, which is descriptive and subject to selection bias.',
    ])+'\n'
    (a.output_dir/'DAYTIME_SPILLOVER.md').write_text(daytime_md,encoding='utf-8')
    print(json.dumps(dict(group_summary=[dict(group=k,users=len(g),conversion_pct=calc(g,'conversion_pct'),orders_per_user=calc(g,'orders_per_user'),aov=calc(g,'aov_per_order'),gmv_per_user=calc(g,'gmv_per_user'),variable_margin_per_user=calc(g,'variable_margin_per_user')) for k,g in groups.items()],effects=effects,randomization_checks=randomization),indent=2))
if __name__=='__main__': main()


