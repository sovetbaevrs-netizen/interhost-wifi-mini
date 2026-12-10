"""Coalesced per-tab refresh, with a retry when the router worker is busy."""
class RefreshPlan:
    INTERVALS={'Обзор':30,'Устройства':10,'Топология':60,'Wi-Fi':45,'Mesh':60,'Дети':10,'Скорость':5,'Трафик':20,'Безопасность':60,'Диагностика':60,'Журналы':5,'Система':60}
    def __init__(self):
        self.page=None;self.due=0;self.generation=0
    def select(self,page,now,force=False):
        if force or page!=self.page:
            self.page=page;self.due=now;self.generation+=1;return True
        return False
    def ready(self,now):return self.page is not None and now>=self.due
    def accepted(self,now):self.due=now+self.INTERVALS.get(self.page,30)
    def retry(self,now):self.due=now+1
