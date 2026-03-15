// State
let sessionId = null;
let currentTaskId = null;
let currentImageUrl = null;
let currentVideoUrl = null;

// History storage
const history = [];
let activeHistoryIndex = -1;

// DOM elements
const promptInput = document.getElementById('prompt');
const videoPromptInput = document.getElementById('videoPrompt');
const generateBtn = document.getElementById('generateBtn');
const generateVideoBtn = document.getElementById('generateVideoBtn');
const statusLog = document.getElementById('statusLog');
const previewImage = document.getElementById('previewImage');
const imagePlaceholder = document.getElementById('imagePlaceholder');
const imageContent = document.getElementById('imageContent');
const videoPlayer = document.getElementById('videoPlayer');
const videoPlaceholder = document.getElementById('videoPlaceholder');
const videoContent = document.getElementById('videoContent');
const videoActions = document.getElementById('videoActions');
const downloadBtn = document.getElementById('downloadBtn');
const historyList = document.getElementById('historyList');

// Image upload elements
const uploadArea = document.getElementById('uploadArea');
const imageInput = document.getElementById('imageInput');

// Logger
function log(message, type = 'info') {
    const timestamp = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    const line = document.createElement('div');
    line.innerHTML = `<span class="timestamp">[${timestamp}]</span> <span class="${type}">${message}</span>`;
    statusLog.appendChild(line);
    statusLog.scrollTop = statusLog.scrollHeight;
    console.log(`[${timestamp}] ${message}`);
}

function clearLog() {
    statusLog.innerHTML = '';
}

// Add to history
function addToHistory(prompt, sessionId) {
    const item = {
        prompt,
        sessionId,
        imageUrl: null,
        videoUrl: null,
        status: 'pending',
        timestamp: new Date().toLocaleString('zh-CN')
    };
    history.unshift(item);
    if (history.length > 20) history.pop();
    activeHistoryIndex = 0;
    renderHistory();
    return item;
}

// Update history item
function updateHistory(index, data) {
    if (history[index]) {
        Object.assign(history[index], data);
        renderHistory();
    }
}

// Render history list
function renderHistory() {
    if (history.length === 0) {
        historyList.innerHTML = '<div class="history-empty">暂无生成记录</div>';
        return;
    }

    historyList.innerHTML = history.map((item, index) => `
        <div class="history-item ${index === activeHistoryIndex ? 'active' : ''}" data-index="${index}">
            ${item.imageUrl ? `<img class="history-item-thumb" src="${escapeHtml(item.imageUrl)}" alt="">` : ''}
            <div class="history-item-content">
                <div class="history-item-prompt">${escapeHtml(item.prompt)}</div>
                <div class="history-item-meta">
                    <span>${item.timestamp}</span>
                    <span class="history-item-status">
                        <span class="status-dot ${item.status === 'done' ? 'done' : item.status === 'failed' ? 'failed' : ''}"></span>
                        ${item.status === 'done' ? '已完成' : item.status === 'failed' ? '失败' : '处理中'}
                    </span>
                </div>
            </div>
        </div>
    `).join('');

    // Add click handlers
    document.querySelectorAll('.history-item').forEach(el => {
        el.addEventListener('click', () => {
            activeHistoryIndex = parseInt(el.dataset.index);
            loadFromHistory(activeHistoryIndex);
            renderHistory();
        });
    });
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Load from history
function loadFromHistory(index) {
    const item = history[index];
    if (!item) return;

    promptInput.value = item.prompt;
    sessionId = item.sessionId;

    if (item.imageUrl) {
        currentImageUrl = item.imageUrl;
        previewImage.src = currentImageUrl;
        previewImage.style.display = 'block';
        imagePlaceholder.style.display = 'none';
        generateVideoBtn.disabled = false;
    }

    if (item.videoUrl) {
        currentVideoUrl = item.videoUrl;
        videoPlayer.src = currentVideoUrl;
        videoPlayer.style.display = 'block';
        videoPlaceholder.style.display = 'none';
        videoActions.style.display = 'flex';
        downloadBtn.href = currentVideoUrl;
    }
}

// Show image
function showImage(url) {
    currentImageUrl = url;
    previewImage.src = url;
    previewImage.style.display = 'block';
    imagePlaceholder.style.display = 'none';
    generateVideoBtn.disabled = false;

    // Update history thumbnail
    updateHistory(0, { imageUrl: url });
}

// Show video - use server proxy to avoid CORS
async function showVideo(url) {
    try {
        log('正在加载视频...');

        // Use server-side proxy to download video
        const proxyUrl = '/api/download-video?url=' + encodeURIComponent(url);

        // Show video player
        videoPlayer.src = proxyUrl;
        videoPlayer.style.display = 'block';
        videoPlaceholder.style.display = 'none';
        videoActions.style.display = 'flex';

        // Set download button to direct URL (will work for download)
        downloadBtn.href = url;
        downloadBtn.download = 'video.mp4';

        // Try to play
        videoPlayer.load();
        setTimeout(() => {
            videoPlayer.play().catch(e => console.log('Auto-play prevented:', e));
        }, 500);

        log('视频已准备好', 'success');
    } catch (error) {
        log('视频加载失败: ' + error.message, 'error');
    }
}

// Image upload handling
uploadArea.addEventListener('click', () => imageInput.click());

uploadArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    uploadArea.classList.add('dragover');
});

uploadArea.addEventListener('dragleave', () => {
    uploadArea.classList.remove('dragover');
});

uploadArea.addEventListener('drop', (e) => {
    e.preventDefault();
    uploadArea.classList.remove('dragover');
    const file = e.dataTransfer.files[0];
    if (file && file.type.startsWith('image/')) {
        handleImageFile(file);
    }
});

imageInput.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (file) {
        handleImageFile(file);
    }
});

async function handleImageFile(file) {
    log('上传图片中...');

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/api/upload-image', {
            method: 'POST',
            body: formData
        });

        const data = await response.json();

        if (data.success) {
            // 显示本地预览
            const reader = new FileReader();
            reader.onload = (e) => {
                previewImage.src = e.target.result;
                previewImage.style.display = 'block';
                imagePlaceholder.style.display = 'none';
            };
            reader.readAsDataURL(file);

            // 保存服务器URL
            currentImageUrl = data.image_url;
            generateVideoBtn.disabled = false;
            log('图片上传成功', 'success');
        } else {
            throw new Error(data.error);
        }
    } catch (error) {
        log('上传失败: ' + error.message, 'error');
    }
}

// Generate image
generateBtn.addEventListener('click', async () => {
    const prompt = promptInput.value.trim();
    if (!prompt) {
        alert('请输入图片描述');
        return;
    }

    clearLog();
    sessionId = crypto.randomUUID();
    generateBtn.disabled = true;
    generateBtn.innerHTML = '<span class="spinner"></span> 生成中...';
    log('提交图片生成任务...');

    // Hide previous results
    videoPlayer.style.display = 'none';
    videoPlaceholder.style.display = 'flex';
    videoActions.style.display = 'none';

    // Add to history
    addToHistory(prompt, sessionId);

    try {
        const response = await fetch('/api/generate-image', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompt, session_id: sessionId })
        });

        const data = await response.json();
        log('API响应: ' + JSON.stringify(data), data.success ? 'success' : 'error');

        if (data.success) {
            currentTaskId = data.task_id;
            log('任务ID: ' + currentTaskId);
            updateHistory(0, { status: 'generating' });
            await pollImageTask();
        } else {
            throw new Error(data.error);
        }
    } catch (error) {
        log('生成失败: ' + error.message, 'error');
        generateBtn.disabled = false;
        generateBtn.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="10"/>
                <path d="M12 6v6l4 2"/>
            </svg>
            AI生成图片
        `;
        updateHistory(0, { status: 'failed' });
    }
});

// Poll image task
async function pollImageTask() {
    log('等待图片生成...');

    while (true) {
        await new Promise(r => setTimeout(r, 2000));

        try {
            const response = await fetch('/api/check-task?task_id=' + currentTaskId);
            const data = await response.json();

            const taskStatus = data.data?.status || data.status;
            log('状态: ' + taskStatus);

            if (taskStatus === 'done') {
                const imageUrls = data.data.image_urls;
                currentImageUrl = imageUrls && imageUrls.length > 0 ? imageUrls[0] : null;

                if (currentImageUrl) {
                    showImage(currentImageUrl);
                    log('图片生成完成!', 'success');
                    updateHistory(0, { imageUrl: currentImageUrl, status: 'done' });
                }
                break;
            } else if (taskStatus === 'failed') {
                log('图片生成失败', 'error');
                updateHistory(0, { status: 'failed' });
                break;
            }
        } catch (error) {
            log('查询失败: ' + error.message, 'error');
        }
    }

    generateBtn.disabled = false;
    generateBtn.innerHTML = `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="10"/>
            <path d="M12 6v6l4 2"/>
        </svg>
        AI生成图片
    `;
}

// Generate video button
generateVideoBtn.addEventListener('click', async () => {
    if (!currentImageUrl) {
        alert('请先上传或生成图片');
        return;
    }

    // Reset progress bar
    document.getElementById('progressFill').style.width = '0%';
    document.getElementById('progressContainer').style.display = 'none';
    document.getElementById('waitText').style.display = 'flex';

    log('提交视频生成任务...', 'info');
    generateVideoBtn.disabled = true;
    generateVideoBtn.innerHTML = '<span class="spinner"></span> 生成中...';

    try {
        const response = await fetch('/api/confirm-image', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                image_url: currentImageUrl,
                session_id: sessionId
            })
        });

        const data = await response.json();
        log('API响应: ' + JSON.stringify(data), data.success ? 'success' : 'error');

        if (data.success) {
            currentTaskId = data.task_id;
            log('视频任务ID: ' + currentTaskId);
            updateHistory(0, { status: 'generating' });
            await pollVideoTask();
        } else {
            throw new Error(data.error);
        }
    } catch (error) {
        log('生成失败: ' + error.message, 'error');
        generateVideoBtn.disabled = false;
        generateVideoBtn.innerHTML = `
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="2" y="4" width="20" height="16" rx="2"/>
                <path d="M10 9l5 3-5 3V9z"/>
            </svg>
            生成视频
        `;
    }
});

// Poll video task
async function pollVideoTask() {
    log('开始生成视频...');

    // Show progress bar
    const progressContainer = document.getElementById('progressContainer');
    const progressFill = document.getElementById('progressFill');
    const progressText = document.getElementById('progressText');
    const waitText = document.getElementById('waitText');

    progressContainer.style.display = 'block';
    waitText.style.display = 'none';

    let progress = 0;
    const progressInterval = setInterval(() => {
        if (progress < 90) {
            progress += Math.random() * 5;
            progressFill.style.width = Math.min(progress, 90) + '%';
            progressText.textContent = '生成中: ' + Math.round(Math.min(progress, 90)) + '%';
        }
    }, 2000);

    while (true) {
        await new Promise(r => setTimeout(r, 2000));

        try {
            const response = await fetch('/api/check-task?task_id=' + currentTaskId);
            const data = await response.json();

            const taskStatus = data.data?.status || data.status;
            log('状态: ' + taskStatus);

            if (taskStatus === 'done') {
                clearInterval(progressInterval);
                progressFill.style.width = '100%';
                progressText.textContent = '生成完成!';

                currentVideoUrl = data.data.video_url;

                if (currentVideoUrl) {
                    log('视频生成完成，开始下载...', 'success');

                    // Direct download
                    const a = document.createElement('a');
                    a.href = currentVideoUrl;
                    a.download = 'video_' + Date.now() + '.mp4';
                    a.target = '_blank';
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);

                    // Show video and play
                    setTimeout(() => {
                        showVideo(currentVideoUrl);
                        progressContainer.style.display = 'none';
                        waitText.style.display = 'flex';
                        log('视频已下载并开始播放', 'success');
                    }, 500);

                    updateHistory(0, { videoUrl: currentVideoUrl, status: 'done' });
                }
                break;
            } else if (taskStatus === 'failed') {
                clearInterval(progressInterval);
                log('视频生成失败', 'error');
                progressContainer.style.display = 'none';
                waitText.style.display = 'flex';
                updateHistory(0, { status: 'failed' });
                break;
            }
        } catch (error) {
            log('查询失败: ' + error.message, 'error');
        }
    }

    generateVideoBtn.disabled = false;
    generateVideoBtn.innerHTML = `
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="2" y="4" width="20" height="16" rx="2"/>
            <path d="M10 9l5 3-5 3V9z"/>
        </svg>
        生成视频
    `;
}

// Auto-focus textarea
promptInput.focus();
