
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
const exportCsvBtn = document.getElementById('exportCsv');
const refreshResultsBtn = document.getElementById('refreshResults');
const resultFilter = document.getElementById('resultFilter');
const clearAllBtn = document.getElementById('clearAll');


const resultsBody = document.getElementById('resultsBody');
const statsGrid = document.getElementById('stats');


const audioModal = document.getElementById('audioModal');
const inlinePlayer = document.getElementById('inlinePlayer');
const closeBtn = document.querySelector('.close');


const navBtns = document.querySelectorAll('.nav-btn');
const tabs = document.querySelectorAll('.tab');


function switchTab(tabId) {

    tabs.forEach(tab => tab.classList.remove('active'));
    document.getElementById(tabId).classList.add('active');
    

    navBtns.forEach(btn => {
        if (btn.dataset.tab === tabId) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });
    

    if (tabId === 'reports-tab') {
        loadResults(currentPage, currentFilter);
    }

    if (tabId === 'stats-tab') {
        loadStats();
    }
}

navBtns.forEach(btn => {
    btn.addEventListener('click', () => {
        switchTab(btn.dataset.tab);
    });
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
    window.selectedFiles = allowedFiles;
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
        alert('Upload error');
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
                // После завершения переключаемся на вкладку Reports и обновляем данные
                switchTab('reports-tab');
                loadResults(0, currentFilter);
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
    } catch (error) {
        console.error('Load results error:', error);
    }
}

function displayResults(results) {
    if (results.length === 0) {
        resultsBody.innerHTML = '<tr><td colspan="7" style="text-align: center;">No results</td></tr>';
        return;
    }

    resultsBody.innerHTML = results.map(r => {
        const goodProb = (1 - r.confidence) * 100;
        const isUncertain = (goodProb >= 40 && goodProb <= 60);
        const rowClass = isUncertain ? 'uncertain-row' : '';

        let feedbackHtml = '';
           if (r.feedback) {
                feedbackHtml = `
                    <span class="feedback-status" title="User marked as ${r.feedback}">${r.feedback === 'correct' ? '✅' : '❌'}</span>
                    <button class="btn-feedback-change" data-id="${r.id}" title="Change feedback">🔄</button>
                `;
            } else {
                feedbackHtml = `
                    <button class="btn-feedback" data-id="${r.id}" data-feedback="correct" title="Mark as correct">✅</button>
                    <button class="btn-feedback" data-id="${r.id}" data-feedback="incorrect" title="Mark as incorrect">❌</button>
                `;
            }

        return `
            <tr class="${rowClass}">
                <td>${r.filename}</td>
                <td>
                    <span class="badge-${r.result === 'GOOD' ? 'good' : 'bad'}">
                        ${r.result}
                    </span>
                </td>
                <td>${goodProb.toFixed(1)}%</td>
                <td>${r.duration ? formatDuration(r.duration) : '—'}</td>
                <td>${new Date(r.created_at).toLocaleString()}</td>
                <td>
                    <button class="btn-icon" onclick="playAudio(${r.id})" title="Play">▶️</button>
                    <button class="btn-icon" onclick="downloadAudio(${r.id})" title="Download">⬇️</button>
                </td>
                <td class="feedback-cell">${feedbackHtml}</td>
            </tr>
        `;
    }).join('');

    document.querySelectorAll('.btn-feedback').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            e.stopPropagation();
            const recordId = btn.dataset.id;
            const feedback = btn.dataset.feedback;
            await saveFeedback(recordId, feedback);
        });
    });

    document.querySelectorAll('.btn-feedback-change').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            e.stopPropagation();
            const recordId = btn.dataset.id;
            if (confirm('Reset feedback?')) {
                await saveFeedback(recordId, null);
            }
        });
    });

//    document.querySelectorAll('.btn-feedback').forEach(btn => {
//        btn.addEventListener('click', async (e) => {
//            e.stopPropagation();
//            const recordId = btn.dataset.id;
//            const feedback = btn.dataset.feedback;
//            try {
//                const response = await fetch(`/api/feedback/${recordId}`, {
//                    method: 'POST',
//                    headers: { 'Content-Type': 'application/json' },
//                    body: JSON.stringify({ feedback })
//                });
//                if (response.ok) {
//                    // Перезагружаем текущую страницу результатов, чтобы обновить состояние
//                    loadResults(currentPage, currentFilter);
//                } else {
//                    alert('Failed to save feedback');
//                }
//            } catch (error) {
//                console.error('Feedback error:', error);
//                alert('Error saving feedback');
//            }
//        });
//    });
}
async function saveFeedback(recordId, feedback) {
    try {
        const response = await fetch(`/api/feedback/${recordId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ feedback: feedback || '' })
        });
        if (response.ok) {
            loadResults(currentPage, currentFilter);
        } else {
            alert('Failed to save feedback');
        }
    } catch (error) {
        console.error('Feedback error:', error);
        alert('Error saving feedback');
    }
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

        statsGrid.innerHTML = `
            <div class="stat-card">
                <div class="value">${stats.total}</div>
                <div class="label">Total processed</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.ok}</div>
                <div class="label">GOOD</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.not_ok}</div>
                <div class="label">BAD</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.ok_percentage.toFixed(1)}%</div>
                <div class="label">Good ratio</div>
            </div>
            <div class="stat-card">
                <div class="value">${stats.avg_processing_time}s</div>
                <div class="label">Avg. processing time</div>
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


if (clearAllBtn) {
    clearAllBtn.addEventListener('click', async () => {
        console.log('Clear button clicked');
        if (!confirm('Are you sure? This will delete all uploaded files and results.')) {
            return;
        }

        try {
            const response = await fetch('/api/clear', { method: 'DELETE' });
            if (response.ok) {
                await loadResults(0, currentFilter);
                await loadStats();
            } else {
                alert('Failed to clear data');
            }
        } catch (error) {
            console.error('Clear error:', error);
            alert('Error while clearing data');
        }
    });
}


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


window.playAudio = async (id) => {
    try {
        inlinePlayer.src = `/api/audio/${id}`;
        inlinePlayer.load();
        audioModal.style.display = 'block';
    } catch (error) {
        console.error('Play error:', error);
        alert('Could not play the file');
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
        alert('Could not download the file');
    }
};

if (closeBtn) {
    closeBtn.addEventListener('click', () => {
        audioModal.style.display = 'none';
        inlinePlayer.pause();
        inlinePlayer.src = '';
    });
}

window.addEventListener('click', (event) => {
    if (event.target === audioModal) {
        audioModal.style.display = 'none';
        inlinePlayer.pause();
        inlinePlayer.src = '';
    }
});

loadStats();
