"""Local report exports. Measurements are samples, not SLA guarantees."""
from datetime import datetime
from pathlib import Path
import os

def xlsx(path,host,summary,speed,watch):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    from openpyxl.chart import LineChart,Reference
    wb=Workbook();ws=wb.active;ws.title='Сводка';ws.append(['INTERHOST — качество сети',host]);ws.append(['Показатель','Значение']);
    for row in summary:ws.append(row)
    s=wb.create_sheet('Скорость');s.append(['Дата','Загрузка Мбит/с','Отдача Мбит/с','HTTPS мс','Ошибка'])
    for t,d,u,l,e in sorted(speed,key=lambda r:r[0]):s.append([datetime.fromtimestamp(t),d,u,l,e or None]);s.cell(s.max_row,1).number_format='dd.mm.yyyy hh:mm'
    w=wb.create_sheet('Доступность');w.append(['Дата','Шлюз TCP','Интернет TCP','DNS'])
    for t,g,i,d in watch:w.append([datetime.fromtimestamp(t),g,i,d]);w.cell(w.max_row,1).number_format='dd.mm.yyyy hh:mm'
    for sh,widths in [(ws,[47,28]),(s,[23,23,23,18,38]),(w,[23,18,20,16])]:
        sh.freeze_panes='A2';sh.auto_filter.ref=sh.dimensions
        for i,wd in enumerate(widths,1):sh.column_dimensions[chr(64+i)].width=wd
        for cell in sh[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='016660')
    if len(speed)>1:
        chart=LineChart();chart.title='Скорость интернета';chart.y_axis.title='Мбит/с';chart.add_data(Reference(s,min_col=2,max_col=3,min_row=1,max_row=s.max_row),titles_from_data=True);chart.set_categories(Reference(s,min_col=1,min_row=2,max_row=s.max_row));chart.width=24;chart.height=12;s.add_chart(chart,'G2')
    wb.save(path)

def pdf(path,host,summary,speed,watch):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    font=next((p for p in [Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')] if p.exists()),None)
    if font is None:raise ValueError('Не найден шрифт с кириллицей (Arial)')
    pdfmetrics.registerFont(TTFont('NetworkReport',str(font)));c=canvas.Canvas(str(path),pagesize=(595,842));c.setTitle('INTERHOST Network Report');c.setFillColorRGB(0,.4,.37);c.rect(0,770,595,72,fill=1,stroke=0);c.setFillColorRGB(1,1,1);c.setFont('NetworkReport',19);c.drawString(35,805,'INTERHOST | Качество интернета');c.setFont('NetworkReport',10);c.drawString(35,785,'Роутер: '+host+' • '+datetime.now().strftime('%d.%m.%Y'));y=745
    for i,(k,v) in enumerate(summary):
        c.setFillColorRGB(.92,.96,.95) if i%2==0 else c.setFillColorRGB(1,1,1);c.rect(35,y-8,525,23,fill=1,stroke=0);c.setFillColorRGB(.08,.17,.19);c.setFont('NetworkReport',10);c.drawString(43,y,k);c.drawRightString(552,y,'—' if v is None else str(v));y-=25
    c.setFont('NetworkReport',9);c.drawString(35,y-8,'Доступность рассчитана по TCP-пробам, а не непрерывному наблюдению.');y-=48;c.setFont('NetworkReport',12);c.drawString(35,y,'Замеры скорости (Мбит/с)');valid=sorted([r for r in speed if r[1] is not None and not r[4]],key=lambda r:r[0]);bottom=74;top=y-22;left=67;right=548
    if len(valid)>1:
        peak=max([1]+[max(r[1],r[2] or 0) for r in valid]);start=valid[0][0];end=max(start+1,valid[-1][0]);c.setFont('NetworkReport',8)
        for j in range(5):
            yy=bottom+(top-bottom)*j/4;c.setStrokeColorRGB(.83,.87,.87);c.line(left,yy,right,yy);c.setFillColorRGB(.1,.2,.2);c.drawRightString(left-5,yy,str(round(peak*j/4)))
        for k,color in [(1,(0,.55,.47)),(2,(.77,.44,.12))]:
            c.setStrokeColorRGB(*color);prev=None
            for r in valid:
                if r[k] is None:prev=None;continue
                x=left+(right-left)*(r[0]-start)/(end-start);yy=bottom+(top-bottom)*r[k]/peak
                if prev and r[0]-prev[0]<=3600:c.line(prev[1],prev[2],x,yy)
                c.circle(x,yy,1,stroke=1,fill=0);prev=(r[0],x,yy)
        c.setFillColorRGB(.1,.2,.2);c.drawString(left,55,datetime.fromtimestamp(start).strftime('%d.%m %H:%M'));c.drawRightString(right,55,datetime.fromtimestamp(end).strftime('%d.%m %H:%M'));c.drawString(left,40,'Бирюзовый — загрузка; оранжевый — отдача')
    else:c.drawString(35,top-20,'Недостаточно успешных измерений для графика.')
    c.save()
