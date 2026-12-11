"""Capture real Tkinter windows with synthetic data only. Run under Xvfb."""
import copy
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch
from PIL import ImageGrab
import mini
from dashboard import Dashboard
from test_dashboard import Fake

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'docs'/'screenshots'
OUT.mkdir(parents=True,exist_ok=True)

class Demo(Fake):
    own_ip='192.168.1.20'
    def api(self,ep,params=None):
        if ep=='misystem/devicelist':
            entries=[
                ('20','Рабочий ПК','PC','192.168.1.20',1,1),
                ('21','Samsung Galaxy','Samsung Galaxy','192.168.1.21',1,1),
                ('22','iPad','iPad','192.168.1.22',1,0),
                ('23','Smart TV','Smart TV','192.168.1.23',1,1),
                ('24','IP Camera','IP Camera','192.168.1.24',1,1),
                ('25','Ноутбук','Laptop','192.168.1.25',0,1),
                ('26','Принтер','Printer','192.168.1.26',1,1)]
            return {'code':0,'list':[{'mac':'02:00:00:00:00:'+n,'name':name,'model':model,'online':on,'ip':[ip],'authority':{'wan':wan},'statistics':{'download':str(1234567890+i*7000000),'upload':'1234567','downspeed':str(3000000+i*1200000),'upspeed':'200000','online':'300'}} for i,(n,name,model,ip,on,wan) in enumerate(entries)]}
        if ep=='misystem/status':
            d=super().api(ep,params);d['hardware']['version']='demo';d['wan'].update(downspeed='25600000',upspeed='7800000');return d
        return super().api(ep,params)

def capture(w,name,root):
    w.lift();root.update_idletasks();root.update();time.sleep(.25);root.update()
    x,y=w.winfo_rootx(),w.winfo_rooty()
    width,height=w.winfo_width(),w.winfo_height()
    if width<200 or height<150 or x<0 or y<0 or x+width>root.winfo_screenwidth() or y+height>root.winfo_screenheight():
        raise RuntimeError(f'Invalid screenshot geometry: {name}: {x},{y} {width}x{height}')
    img=ImageGrab.grab(bbox=(x,y,x+width,y+height))
    img.save(OUT/name,optimize=True)
    print(name,img.size)

def dialog_capture(root,fn,name):
    before=set(root.winfo_children())
    fn();root.update()
    windows=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w not in before and w.winfo_ismapped()]
    if len(windows)!=1:raise RuntimeError(f'Expected one visible dialog: {name}: {windows}')
    w=windows[0];capture(w,name,root);w.destroy();root.update()

def main():
    with tempfile.TemporaryDirectory() as tmp,patch.object(mini,'BASE',Path(tmp)),patch.object(mini,'CONFIG',Path(tmp)/'settings.json'),patch.object(mini.App,'init_tray',lambda self:None),patch.object(Dashboard,'auto_refresh',lambda self:None),patch.object(mini.App,'tick',lambda self:None):
        root=tk.Tk()
        cfg=copy.deepcopy(mini.DEFAULT);cfg.update(speed_auto=False,identify=False,watch_enabled=False,auto=False,check_updates=False,notify=False,dark=True)
        app=mini.App(root,cfg,startup_setup=False);router=Demo(1)
        app.router=router;app.connected=True;app.accept_rows(router.devices());app.status.set('Демонстрация • 192.168.1.1');app.speed.set('WAN ↓ 25.60  ↑ 7.80 Мбит/с (API)')
        labels=[('Компьютер','Работа'),('Телефон','Дети'),('Планшет','Дети'),('Телевизор','Телевизоры'),('Камера','Работа'),('Компьютер','Взрослые'),('Принтер','Работа')]
        cfg['groups'].append('Работа')
        for i,(category,group) in enumerate(labels,20):
            app.meta(f'02:00:00:00:00:{i}').update(device_type=category,group=group,fav=i in (20,21),owner='Демо' if i==21 else '',location='Кабинет' if i==21 else '')
        app.rebuild_tabs();app.render()
        p=app.panel
        from smoke_input_styles import check
        check(root,app.style)
        root.geometry('1280x800+100+70');root.update()
        now=time.time()
        for i in range(12):
            app.monitor.history.add(cfg['host'],76+i%4*4.2,31+i%3*3.7,42+i%5,now=now-(11-i)*1800,server='LibreSpeed • демонстрация' if i%2 else 'Speedtest.net • демонстрация')
        p.update_speed();p.show_over(p.read_over(router));p.select('Обзор');p.over_period.set('24 часа');p.draw_over()
        capture(root,'01-overview.png',root)
        p.select('Устройства');p.update_clients();p.ct.selection_set('02:00:00:00:00:21')
        capture(root,'02-devices.png',root)
        dialog_capture(root,p.device_card,'03-device-card.png')
        p.select('Скорость');p.speed_period.set('24 часа');p.update_speed()
        capture(root,'04-speed.png',root)
        dialog_capture(root,p.professional_window,'05-professional-center.png')
        dialog_capture(root,p.groups_window,'06-groups.png')
        dialog_capture(root,p.event_rules_window,'07-automation.png')
        # Seed a full day of synthetic counters, then query the actual UI.
        from traffic_history import WAN
        import math
        stamp=int(time.time())-86400
        counters=[(0,0) for _ in labels]
        for i in range(481):
            rows=[]
            for j,(category,group) in enumerate(labels):
                down=max(0,((j+1)*1.2+4*math.sin(i/18+j)+3*math.sin(i/7))*1e6)
                up=down*(.13+j*.025)
                oldd,oldu=counters[j];counters[j]=(oldd+int(down*180/8),oldu+int(up*180/8))
                rows.append((f'02:00:00:00:00:{20+j}',app.name(app.rows[j]) if j<len(app.rows) else category,*counters[j],down,up))
            rows.append((WAN,'WAN (роутер)',sum(r[2] for r in rows),sum(r[3] for r in rows),sum(r[4] for r in rows),sum(r[5] for r in rows)))
            app.traffic_history.add(cfg['host'],rows,10000+i*180,now=stamp+i*180)
        p.select('Трафик');p.traffic_book.select(p.ta_page);p.ta_period.set('24 часа');root.update()
        until=time.monotonic()+20
        while p.ta_result is None and time.monotonic()<until:
            root.update();time.sleep(.025)
        assert p.ta_result is not None,p.ta_status.get()
        assert p.ta_result['download']>0 and p.ta_result['samples']>=470
        capture(root,'08-traffic-analysis.png',root)
        p.ta_detail_book.select(p.ta_rating_page);root.update()
        capture(root,'09-traffic-rating.png',root)
        from openpyxl import load_workbook
        report=Path(tmp)/'traffic-analysis.xlsx'
        with patch('traffic_views.filedialog.asksaveasfilename',return_value=str(report)):
            p.traffic_export(True)
        assert report.exists(),p.ta_status.get()
        wb=load_workbook(report);assert len(wb['По времени']._charts)==2;wb.close()
        dialog_capture(root,p.availability_window,'10-monitor.png')
        dialog_capture(root,p.quota_window,'11-quotas.png')
        dialog_capture(root,p.heatmap_window,'12-heatmap.png')
        app.closing=True
        for job in root.tk.call('after','info'):root.after_cancel(job)
        app.hotkey.stop();app.identity_pool.shutdown(wait=False,cancel_futures=True);root.destroy()

    names=[
        ('01-overview.png','Обзор сети'),('02-devices.png','Устройства и фильтры'),('03-device-card.png','Редактирование карточки устройства'),
        ('04-speed.png','История скорости интернета'),('05-professional-center.png','Центр Network Pro 7.1'),('06-groups.png','Менеджер групп'),('07-automation.png','Конструктор событийных правил'),('08-traffic-analysis.png','Аналитика трафика за период'),('09-traffic-rating.png','Рейтинг потребления трафика'),('10-monitor.png','Мониторинг устройств'),('11-quotas.png','Лимиты трафика'),('12-heatmap.png','Тепловая карта')]
    gallery='<!-- screenshots:start -->\n## Скриншоты интерфейса\n\nСнимки реальных окон версии 7.1, автоматически полученные в Tkinter под Linux/Xvfb на демонстрационных данных, без подключения к физическому роутеру. Внешний вид окон Windows может немного отличаться. IP, MAC, показатели скорости и имена устройств на снимках — условные.\n\n'
    for filename,title in names:
        gallery+=f'### {title}\n\n![{title}](docs/screenshots/{filename})\n\n'
    gallery+='<!-- screenshots:end -->\n\n'
    p=ROOT/'README.md';s=p.read_text(encoding='utf-8')
    if '<!-- screenshots:start -->' in s:
        a=s.index('<!-- screenshots:start -->');b=s.index('<!-- screenshots:end -->',a)+len('<!-- screenshots:end -->')
        s=s[:a]+gallery+s[b:].lstrip('\n')
    else:
        marker='## Что нового в версии 7.1'
        if marker not in s:raise RuntimeError('README marker not found')
        s=s.replace(marker,gallery+marker,1)
    p.write_text(s,encoding='utf-8')

if __name__=='__main__':main()
