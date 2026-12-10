"""Responsive Tk Canvas charts, with real time axes and missing-data gaps."""
import time, math
from datetime import datetime

def chart(c,rows,series,span,unit,dark=True,now=None,max_gap=120):
    c.delete('all');w=c.winfo_width();h=c.winfo_height();now=time.time() if now is None else now
    fg='#A5B9BB' if dark else '#52696E';grid='#304247' if dark else '#DCE5E4';c.configure(bg='#18292D' if dark else '#FFFFFF')
    if w<150 or h<85:return
    left,right,top,bottom=61,w-12,29,h-28
    rows=sorted([r for r in rows if now-span<=r[0]<=now],key=lambda r:r[0]);vals=[r[k] for r in rows for k,_,_ in series if r[k] is not None];peak=max(vals+[1]);step=10**math.floor(math.log10(peak));scale=math.ceil(peak/step)*step
    for i in range(5):
        y=bottom-(bottom-top)*i/4;c.create_line(left,y,right,y,fill=grid);c.create_text(left-5,y,text=f'{scale*i/4:.2g}',anchor='e',fill=fg,font=('Segoe UI',8))
    c.create_text(5,8,text=unit,anchor='nw',fill=fg,font=('Segoe UI',8));lx=left
    for k,label,color in series:
        c.create_line(lx,13,lx+14,13,fill=color,width=3);t=c.create_text(lx+19,13,text=label,anchor='w',fill=fg,font=('Segoe UI',8));lx=c.bbox(t)[2]+12
    for i in range(5):
        t=now-span+span*i/4;x=left+(right-left)*i/4;c.create_text(x,bottom+12,text=datetime.fromtimestamp(t).strftime('%H:%M' if span<=86400 else '%d.%m'),fill=fg,font=('Segoe UI',8))
    if not vals:c.create_text((left+right)/2,(top+bottom)/2,text='Нет измерений за период',fill=fg);return
    for k,_,color in series:
        prev=None
        # At long periods limit drawing objects: preserve extrema and missing points per pixel bucket.
        buckets={}
        width=max(1,int(right-left))
        for r in rows:
            bucket=int((r[0]-now+span)/span*width/2)
            if bucket not in buckets:buckets[bucket]=[r,r,r,r,None]
            b=buckets[bucket];b[1]=r
            if r[k] is None:b[4]=r;continue
            if b[2][k] is None or r[k]<b[2][k]:b[2]=r
            if b[3][k] is None or r[k]>b[3][k]:b[3]=r
        plotted=sorted({r[0]:r for b in buckets.values() for r in b if r is not None}.values(),key=lambda r:r[0]) if len(rows)>width else rows
        for r in plotted:
            v=r[k]
            if v is None:prev=None;continue
            x=left+(right-left)*(r[0]-now+span)/span;y=bottom-(bottom-top)*v/scale
            if prev and r[0]-prev[0]<=max_gap:c.create_line(prev[1],prev[2],x,y,fill=color,width=2)
            c.create_oval(x-2,y-2,x+2,y+2,fill=color,outline='');prev=(r[0],x,y)
