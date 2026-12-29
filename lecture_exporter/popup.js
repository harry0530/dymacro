document.querySelector('#export').addEventListener('click', async () => {
  const status = document.querySelector('#status');
  status.textContent = '표를 확인하고 있습니다…';
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    const results = await chrome.scripting.executeScript({
      target: {tabId: tab.id},
      func: () => {
        const text = element => (element.innerText || element.textContent || '').trim();
        const tables = [...document.querySelectorAll('table')];
        const table = tables.find(item => [...item.querySelectorAll('thead th')]
          .some(th => text(th).includes('강의명')));
        if (!table) return {error: '강의명 열이 있는 표를 찾지 못했습니다. 수강 이력 탭을 열어 주세요.'};
        const headers = [...table.querySelectorAll('thead th')];
        const index = headers.findIndex(th => text(th).includes('강의명'));
        const names = [...table.querySelectorAll('tbody tr')]
          .map(row => text(row.cells[index] || document.createElement('span')))
          .filter(Boolean);
        if (!names.length) return {error: '표에 강의명이 없습니다.'};
        const csv = '\uFEFF강의명\r\n' + names.map(name => '"' + name.replaceAll('"', '""') + '"').join('\r\n') + '\r\n';
        const blob = new Blob([csv], {type: 'text/csv;charset=utf-8'});
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = '강의명_' + new Date().toISOString().slice(0, 10) + '.csv';
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        return {count: names.length};
      }
    });
    const result = results[0]?.result;
    status.textContent = result?.error || (result ? `${result.count}개 강의명을 CSV로 저장했습니다.` : '현재 탭을 읽을 수 없습니다.');
  } catch (error) {
    status.textContent = '이 탭에서는 실행할 수 없습니다. 일반 웹사이트의 수강 이력 화면에서 다시 누르세요.';
  }
});
