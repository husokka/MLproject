
let currentTaskId = null;
let currentPage = 0;
let currentFilter = '';


const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const selectFilesBtn = document.getElementById('selectFiles');
const queueInfo = document.getElementById('queueInfo');
const fileList = document.getElementById('fileList');
const uploadBtn = document.getElementById('uploadBtn');
const progressArea = document.getElementById('progressArea');
const progressFill = document.getElementById('progressFill');
const progressText = document.getElementById('progressText');
const resultsArea = document.getElementById('resultsArea');
const resultsBody = document.getElementById('resultsBody');
const exportCsvBtn = document.getElementById('exportCsv');
const refreshResultsBtn = document.getElementById('refreshResults');
const resultFilter = document.getElementById('resultFilter');
const audioPlayer = document.getElementById('audioPlayer');
const player = document.getElementById('player');
const closePlayer = document.getElementById('closePlayer');


loadStats();
loadResults();


dropZone.addEventListener('click', () => fileInput.click());
dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
});
dropZone.addEventListener('dragleave', () => {
    dropZone.classList.remove('dragover');
});
dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    handleFiles(e.dataTransfer.files);
});

selectFilesBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    fileInput.click();
});

fileInput.addEventListener('change', (e) => {
    handleFiles(e.target.files);
});

function handleFiles(files) {
    if (files.length === 0) return;

    const allowedExtensions = ['.mp3', '.wav', '.m4a', '.ogg', '.amr'];
    const allowedFiles = [];
    const rejectedFiles = [];

    Array.from(files).forEach(file => {
        const ext = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
        if (allowedExtensions.includes(ext)) {
            allowedFiles.push(file);
        } else {
            rejectedFiles.push(file.name);
        }
    });

    // Если есть неподдерживаемые файлы — покажем предупреждение
    if (rejectedFiles.length > 0) {
        alert(`Unsupported file format(s):\n${rejectedFiles.join('\n')}\n\nAllowed: MP3, WAV, M4A, OGG, AMR`);
    }

    if (allowedFiles.length === 0) return;

    fileList.innerHTML = '';
    allowedFiles.forEach(file => {
        const size = (file.size / 1024 / 1024).toFixed(2);
        const item = document.createElement('div');
        item.className = 'file-item';
        item.innerHTML = `
            <span>📄 ${file.name}</span>
            <span>${size} MB</span>
        `;
        fileList.appendChild(item);
    });

    queueInfo.style.display = 'block';
    window.selectedFiles = allowedFiles;  // сохраняем только разрешённые
}

uploadBtn.addEventListener('click', async () => {
    if (!window.selectedFiles || window.selectedFiles.length === 0) return;

    const formData = new FormData();
    Array.from(window.selectedFiles).forEach(file => {
        formData.append('files', file);
    });

    try {
        queueInfo.style.display = 'none';
        progressArea.style.display = 'block';

        const response = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });

        const data = await response.json();
        currentTaskId = data.task_id;


        pollStatus(currentTaskId);

    } catch (error) {
        console.error('Upload error:', error);
        alert('Download error');
        progressArea.style.display = 'none';
        queueInfo.style.display = 'block';
    }
});

async function pollStatus(taskId) {
    const interval = setInterval(async () => {
        try {
            const response = await fetch(`/api/status/${taskId}`);
            const data = await response.json();


            const percent = (data.processed / data.total * 100) || 0;
            progressFill.style.width = `${percent}%`;
            progressText.textContent = `${data.processed}/${data.total} files processed`;

            if (data.status === 'completed') {
                clearInterval(interval);
                progressArea.style.display = 'none';
                loadResults();
                loadStats();
            }

        } catch (error) {
            console.error('Status poll error:', error);
        }
    }, 1000);
}

async function loadResults(page = 0, filter = '') {
    try {
        const url = `/api/results?skip=${page * 100}&limit=100${filter ? `&result_filter=${filter}` : ''}`;
        const response = await fetch(url);
        const data = await response.json();

        displayResults(data.results);
        displayPagination(data.total, page, filter);
        resultsArea.style.display = 'block';

    } catch (error) {
        console.error('Load results error:', error);
    }
}

function displayResults(results) {
    if (results.length === 0) {
        resultsBody.innerHTML = '<tr><td colspan="6" style="text-align: center;">Нет результатов</td></tr>';
        return;
    }

    resultsBody.innerHTML = results.map(r => `
        <tr>
            <td>${r.filename}</td>
            <td>
                <span class="badge-${r.result === 'OK' ? 'ok' : 'notok'}">
                    ${r.result === 'OK' ? '✅ OK' : '❌ NOT OK'}
                </span>
            </td>
            <td>${(r.confidence * 100).toFixed(1)}%</td>
            <td>${r.duration ? formatDuration(r.duration) : '—'}</td>
            <td>${new Date(r.created_at).toLocaleString()}</td>
            <td>
                <button class="btn-icon" onclick="playAudio(${r.id})" title="Прослушать">👂</button>
                <button class="btn-icon" onclick="downloadAudio(${r.id})" title="Скачать">📥</button>
            </td>
        </tr>
    `).join('');
}

function formatDuration(seconds) {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function displayPagination(total, currentPage, filter) {
    const totalPages = Math.ceil(total / 100);
    if (totalPages <= 1) return;

    let pagination = document.getElementById('pagination');
    if (!pagination) {
        pagination = document.createElement('div');
        pagination.id = 'pagination';
        pagination.className = 'pagination';
        document.querySelector('.table-container').after(pagination);
    }

    let buttons = '';
    for (let i = 0; i < totalPages; i++) {
        if (i === 0 || i === totalPages - 1 || (i >= currentPage - 2 && i <= currentPage + 2)) {
            buttons += `<button class="page-btn ${i === currentPage ? 'active' : ''}" onclick="goToPage(${i})">${i + 1}</button>`;
        } else if (i === currentPage - 3 || i === currentPage + 3) {
            buttons += '<span>...</span>';
        }
    }

    pagination.innerHTML = buttons;
}

window.goToPage = (page) => {
    currentPage = page;
    loadResults(page, currentFilter);
};

resultFilter.addEventListener('change', (e) => {
    currentFilter = e.target.value;
    currentPage = 0;
    loadResults(0, currentFilter);
});

async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        const stats = await response.json();

        const statsGrid = document.querySelector('.stats-grid');
        statsGrid.innerHTML = `
            <div class="stat-card">
                <div class="value">${stats.total}</div>
                <div class="label">Total processed</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.ok}</div>
                <div class="label">✅ OK</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.not_ok}</div>
                <div class="label">❌ NOT OK</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.ok_percentage.toFixed(1)}%</div>
                <div class="label">OK ratio</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.avg_processing_time}с</div>
                <div class="label">Average time</div>
            </div>
        `;

    } catch (error) {
        console.error('Load stats error:', error);
    }
}

exportCsvBtn.addEventListener('click', async () => {
    window.location.href = '/api/export/csv';
});

refreshResultsBtn.addEventListener('click', () => {
    loadResults(currentPage, currentFilter);
    loadStats();
});

window.playAudio = async (id) => {
  try {
    const modal = document.getElementById('audioModal');
    const player = document.getElementById('inlinePlayer');
    const closeBtn = document.querySelector('.close');


    player.src = `/api/audio/${id}`;
    player.load();


    modal.style.display = 'block';


    closeBtn.onclick = function() {
      modal.style.display = 'none';
      player.pause();
      player.src = '';
    };


    window.onclick = function(event) {
      if (event.target === modal) {
        modal.style.display = 'none';
        player.pause();
        player.src = '';
      }
    };

  } catch (error) {
    console.error('Play error:', error);
    alert('Couldnt play the file');
  }
};

window.downloadAudio = async (id) => {
      try {

        const a = document.createElement('a');
        a.href = `/api/audio/${id}/download`;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    } catch (error) {
        console.error('Download error:', error);
        alert('Не удалось скачать файл');
    }
};



const clearAllBtn = document.getElementById('clearAll');

if (clearAllBtn) {
    clearAllBtn.addEventListener('click', async () => {
       console.log('Clear button clicked');
    if (!confirm('Are you sure? This will delete all uploaded files and results.')) {
        return;
    }

        try {
            const response = await fetch('/api/clear', { method: 'DELETE' });
            if (response.ok) {
                // Перезагружаем данные
                await loadResults(0, currentFilter);
                await loadStats();
                // Очищаем область результатов
                resultsArea.style.display = 'block';
            } else {
                alert('Failed to clear data');
            }
        } catch (error) {
            console.error('Clear error:', error);
            alert('Error while clearing data');
        }
    });
}


setInterval(loadStats, 30000);