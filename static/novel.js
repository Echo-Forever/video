/**
 * 小说转视频前端逻辑
 * 上传完成后先解析章节，再按章节串行执行分镜、出图、出视频和合成。
 */

class NovelToVideo {
    constructor() {
        this.currentStep = 1;
        this.workflowId = null;
        this.novelId = null;
        this.chapters = [];
        this.storyboards = {};
        this.pollInterval = null;
        this.activeChapterFilter = "all";

        this.init();
    }

    init() {
        this.bindEvents();
        this.loadFromStorage();
        if (this.workflowId) {
            this.refreshWorkflowState();
        }
    }

    bindEvents() {
        document.querySelectorAll(".step-item").forEach((item) => {
            item.addEventListener("click", (e) => {
                const step = parseInt(e.currentTarget.dataset.step, 10);
                if (step <= this.getMaxAccessibleStep()) {
                    this.goToStep(step);
                }
            });
        });

        const uploadArea = document.getElementById("novelUploadArea");
        const fileInput = document.getElementById("novelFileInput");

        uploadArea.addEventListener("click", () => fileInput.click());
        uploadArea.addEventListener("dragover", (e) => {
            e.preventDefault();
            uploadArea.classList.add("dragover");
        });
        uploadArea.addEventListener("dragleave", () => {
            uploadArea.classList.remove("dragover");
        });
        uploadArea.addEventListener("drop", (e) => {
            e.preventDefault();
            uploadArea.classList.remove("dragover");
            const file = e.dataTransfer.files[0];
            if (file) {
                this.handleFileUpload(file);
            }
        });

        fileInput.addEventListener("change", (e) => {
            const file = e.target.files[0];
            if (file) {
                this.handleFileUpload(file);
            }
        });

        document.getElementById("parseNovelBtn").addEventListener("click", () => this.parseNovel());
        document.getElementById("backToStep1Btn").addEventListener("click", () => this.goToStep(1));
        document.getElementById("generateStoryboardBtn").addEventListener("click", () => this.startWorkflow());
        document.getElementById("backToStep2Btn").addEventListener("click", () => this.goToStep(2));
        document.getElementById("startGenerationBtn").addEventListener("click", () => this.goToStep(4));
        document.getElementById("pauseWorkflowBtn").addEventListener("click", () => this.togglePause());
        document.getElementById("cancelWorkflowBtn").addEventListener("click", () => this.cancelWorkflow());
        document.getElementById("downloadAllBtn").addEventListener("click", () => this.downloadAll());
    }

    getMaxAccessibleStep() {
        if (!this.workflowId) {
            return 1;
        }
        if (!this.chapters.length) {
            return 1;
        }
        if (!Object.keys(this.storyboards).length) {
            return 2;
        }
        return 5;
    }

    goToStep(step) {
        this.currentStep = step;

        document.querySelectorAll(".step-item").forEach((item) => {
            const itemStep = parseInt(item.dataset.step, 10);
            item.classList.remove("active", "completed");
            if (itemStep === step) {
                item.classList.add("active");
            } else if (itemStep < step) {
                item.classList.add("completed");
            }
        });

        document.querySelectorAll(".step-content").forEach((content) => {
            content.classList.remove("active");
        });
        document.getElementById(`step${step}`).classList.add("active");
    }

    async handleFileUpload(file) {
        if (!file.name.match(/\.(txt|md)$/i)) {
            alert("请上传 .txt 或 .md 格式的文件");
            return;
        }

        this.setPrimaryButtonState("上传并解析中...");

        try {
            const text = await file.text();
            document.getElementById("novelText").value = text;
            document.getElementById("novelTitle").value = file.name.replace(/\.(txt|md)$/i, "");

            const formData = new FormData();
            formData.append("file", file);
            formData.append("title", document.getElementById("novelTitle").value.trim());
            formData.append("style", document.getElementById("novelStyle").value);
            formData.append("extract_characters", "true");

            const response = await fetch("/api/novel/upload-file", {
                method: "POST",
                body: formData
            });
            const result = await response.json();

            if (!result.success) {
                throw new Error(result.error || "上传失败");
            }

            this.applyWorkflowState(result);
            this.goToStep(2);
        } catch (error) {
            alert(`上传失败: ${error.message}`);
        } finally {
            this.resetPrimaryButtonState();
        }
    }

    async parseNovel() {
        const content = document.getElementById("novelText").value.trim();
        if (!content) {
            alert("请输入小说内容");
            return;
        }

        const title = document.getElementById("novelTitle").value.trim() || "未命名小说";
        const style = document.getElementById("novelStyle").value;

        this.setPrimaryButtonState("解析小说中...");

        try {
            const response = await fetch("/api/novel/upload", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    content,
                    title,
                    style,
                    extract_characters: true
                })
            });
            const result = await response.json();

            if (!result.success) {
                throw new Error(result.error || "解析失败");
            }

            this.applyWorkflowState(result);
            this.goToStep(2);
        } catch (error) {
            alert(`解析失败: ${error.message}`);
        } finally {
            this.resetPrimaryButtonState();
        }
    }

    applyWorkflowState(data) {
        this.workflowId = data.workflow_id || data.id || this.workflowId;
        this.novelId = data.novel_id || data.novelId || this.novelId;
        this.chapters = data.chapters || [];
        this.storyboards = data.storyboards || {};
        this.saveToStorage();
        this.renderChapters();
        this.renderStoryboard();
        this.renderPreview(data);
    }

    chapterStatusLabel(status) {
        const labels = {
            pending: "待处理",
            storyboard: "分镜处理中",
            generating_images: "生成图片中",
            generating_videos: "生成视频中",
            composing: "章节合成中",
            completed: "已完成",
            failed: "失败"
        };
        return labels[status] || status || "待处理";
    }

    chapterStatusClass(status) {
        if (status === "completed") {
            return "completed";
        }
        if (status && status !== "pending") {
            return "processing";
        }
        return "pending";
    }

    renderChapters() {
        const container = document.getElementById("chaptersList");
        container.innerHTML = this.chapters.map((chapter, index) => `
            <div class="chapter-item" data-chapter-id="${chapter.chapter_id}">
                <div class="chapter-number">${index + 1}</div>
                <div class="chapter-info">
                    <div class="chapter-title">${this.escapeHtml(chapter.title)}</div>
                    <div class="chapter-meta">
                        ${chapter.word_count} 字
                        ${chapter.scene_count ? ` · ${chapter.completed_scenes || 0}/${chapter.scene_count} 分镜完成` : ""}
                    </div>
                </div>
                <div class="chapter-status ${this.chapterStatusClass(chapter.status)}">${this.chapterStatusLabel(chapter.status)}</div>
            </div>
        `).join("") || '<div class="empty-state">暂无章节</div>';
    }

    renderTabs() {
        const tabs = document.querySelector(".tabs");
        if (!tabs) {
            return;
        }

        const chapterTabs = this.chapters.map((chapter) => `
            <div class="tab-item ${this.activeChapterFilter === chapter.chapter_id ? "active" : ""}" data-chapter="${chapter.chapter_id}">
                ${this.escapeHtml(chapter.title)}
            </div>
        `).join("");

        tabs.innerHTML = `
            <div class="tab-item ${this.activeChapterFilter === "all" ? "active" : ""}" data-chapter="all">全部章节</div>
            ${chapterTabs}
        `;

        tabs.querySelectorAll(".tab-item").forEach((tab) => {
            tab.addEventListener("click", () => {
                this.activeChapterFilter = tab.dataset.chapter;
                this.renderTabs();
                this.renderStoryboard();
            });
        });
    }

    renderStoryboard() {
        this.renderTabs();

        const container = document.getElementById("storyboardGrid");
        const cards = [];

        Object.entries(this.storyboards).forEach(([chapterId, storyboard]) => {
            if (this.activeChapterFilter !== "all" && this.activeChapterFilter !== chapterId) {
                return;
            }

            (storyboard.scenes || []).forEach((scene) => {
                cards.push(`
                    <div class="scene-card" data-scene-id="${scene.id}">
                        <div class="scene-preview">
                            ${this.renderSceneMedia(scene)}
                        </div>
                        <div class="scene-info">
                            <div class="scene-header">
                                <span class="scene-number">场景 ${scene.scene_number}</span>
                                <span class="scene-duration">${scene.duration}s</span>
                            </div>
                            <div class="scene-prompts">${this.escapeHtml(scene.optimized_image_prompt || scene.image_prompt || "等待分镜生成")}</div>
                        </div>
                    </div>
                `);
            });
        });

        container.innerHTML = cards.join("") || '<div class="empty-state">工作流启动后会在这里逐章显示分镜</div>';
    }

    renderSceneMedia(scene) {
        if (scene.video_url) {
            return `<video src="${this.escapeHtml(scene.video_url)}" controls muted playsinline></video>`;
        }
        if (scene.image_url) {
            return `<img src="${this.escapeHtml(scene.image_url)}" alt="scene preview">`;
        }
        return `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style="width:48px;height:48px;color:var(--text-secondary)">
                <rect x="3" y="3" width="18" height="18" rx="2"/>
                <circle cx="8.5" cy="8.5" r="1.5"/>
                <polyline points="21,15 16,10 5,21"/>
            </svg>
        `;
    }

    async startWorkflow() {
        if (!this.workflowId) {
            alert("请先上传或解析小说");
            return;
        }

        try {
            const response = await fetch("/api/workflow/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ workflow_id: this.workflowId })
            });
            const result = await response.json();
            if (!result.success) {
                throw new Error(result.error || "启动失败");
            }

            this.goToStep(3);
            this.startPolling();
        } catch (error) {
            alert(`启动失败: ${error.message}`);
        }
    }

    startPolling() {
        if (this.pollInterval) {
            clearInterval(this.pollInterval);
        }

        const poll = async () => {
            try {
                await this.refreshWorkflowState();
            } catch (error) {
                console.error("轮询失败:", error);
            }
        };

        poll();
        this.pollInterval = setInterval(poll, 3000);
    }

    async refreshWorkflowState() {
        if (!this.workflowId) {
            return;
        }

        const response = await fetch(`/api/workflow/status?workflow_id=${this.workflowId}`);
        const result = await response.json();

        if (!result.success) {
            throw new Error(result.error || "获取工作流状态失败");
        }

        this.applyWorkflowState(result);
        this.updateProgress(result);

        if (Object.keys(this.storyboards).length && this.currentStep < 3) {
            this.goToStep(3);
        }

        if (result.status === "running" && this.currentStep < 4 && Object.keys(result.video_tasks || {}).length > 0) {
            this.goToStep(4);
        }

        if (result.status === "completed") {
            clearInterval(this.pollInterval);
            this.pollInterval = null;
            this.goToStep(5);
            this.renderExportList(result);
        } else if (result.status === "failed") {
            clearInterval(this.pollInterval);
            this.pollInterval = null;
            alert(`生成失败: ${result.error_message}`);
        }
    }

    updateProgress(data) {
        const progress = data.progress || 0;
        const stepLabels = {
            parsing: "解析章节中...",
            storyboard: "生成章节分镜中...",
            generating_images: "按分镜生成图片中...",
            generating_videos: "按分镜生成视频中...",
            composing: "合成章节视频中...",
            completed: "全部完成"
        };

        const titleBits = [data.novel_title || "小说工作流"];
        if (data.current_chapter_id) {
            const chapter = this.chapters.find((item) => item.chapter_id === data.current_chapter_id);
            if (chapter) {
                titleBits.push(`当前章节：${chapter.title}`);
            }
        }

        document.getElementById("workflowTitle").textContent = titleBits.join(" · ");
        document.getElementById("progressStepLabel").textContent = stepLabels[data.current_step] || "处理中...";
        document.getElementById("progressValue").textContent = `${Math.round(progress)}%`;
        document.getElementById("workflowProgressFill").style.width = `${progress}%`;
        document.getElementById("statChapters").textContent = data.total_chapters || 0;
        document.getElementById("statScenes").textContent = data.total_scenes || 0;
        document.getElementById("statImages").textContent = Object.keys(data.image_tasks || {}).length;
        document.getElementById("statVideos").textContent = Object.keys(data.video_tasks || {}).length;

        const badge = document.getElementById("workflowStatusBadge");
        badge.className = `workflow-status-badge ${data.status}`;
        const statusLabels = {
            pending: "待启动",
            running: "运行中",
            paused: "已暂停",
            completed: "已完成",
            failed: "失败"
        };
        badge.textContent = statusLabels[data.status] || data.status;

        this.renderChapters();
        this.renderStoryboard();
        this.renderPreview(data);
        this.saveToStorage();
    }

    renderPreview(data) {
        const container = document.getElementById("previewGrid");
        const cards = [];

        Object.values(data.storyboards || {}).forEach((storyboard) => {
            (storyboard.scenes || []).forEach((scene) => {
                if (!scene.image_url && !scene.video_url) {
                    return;
                }
                cards.push(`
                    <div class="scene-card">
                        <div class="scene-preview">${this.renderSceneMedia(scene)}</div>
                        <div class="scene-info">
                            <div class="scene-header">
                                <span class="scene-number">${this.escapeHtml(scene.id)}</span>
                                <span class="scene-duration">${this.escapeHtml(scene.status || "")}</span>
                            </div>
                            <div class="scene-prompts">${this.escapeHtml(scene.optimized_motion_prompt || scene.motion_prompt || "")}</div>
                        </div>
                    </div>
                `);
            });
        });

        container.innerHTML = cards.join("") || '<div class="empty-state">生成出的图片和视频会实时出现在这里</div>';
    }

    async togglePause() {
        const btn = document.getElementById("pauseWorkflowBtn");
        const shouldPause = btn.textContent === "暂停";
        const endpoint = shouldPause ? "pause" : "resume";

        try {
            const response = await fetch(`/api/workflow/${endpoint}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ workflow_id: this.workflowId })
            });
            const result = await response.json();

            if (!result.success) {
                throw new Error(result.error || "操作失败");
            }

            btn.textContent = shouldPause ? "继续" : "暂停";
            if (!shouldPause) {
                this.startPolling();
            } else if (this.pollInterval) {
                clearInterval(this.pollInterval);
                this.pollInterval = null;
            }
            await this.refreshWorkflowState();
        } catch (error) {
            alert(`操作失败: ${error.message}`);
        }
    }

    async cancelWorkflow() {
        if (!confirm("确定要取消当前工作流吗？")) {
            return;
        }

        try {
            const response = await fetch("/api/workflow/cancel", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ workflow_id: this.workflowId })
            });
            const result = await response.json();

            if (!result.success) {
                throw new Error(result.error || "取消失败");
            }

            if (this.pollInterval) {
                clearInterval(this.pollInterval);
                this.pollInterval = null;
            }
            this.reset();
            this.goToStep(1);
        } catch (error) {
            alert(`取消失败: ${error.message}`);
        }
    }

    renderExportList(data) {
        const container = document.getElementById("exportList");
        const outputMap = new Set(data.output_videos || []);

        container.innerHTML = this.chapters.map((chapter, index) => {
            const chapterVideoUrl = chapter.output_video;
            const hasVideo = chapterVideoUrl && outputMap.has(chapterVideoUrl);
            return `
                <div class="chapter-item">
                    <div class="chapter-number">${index + 1}</div>
                    <div class="chapter-info">
                        <div class="chapter-title">${this.escapeHtml(chapter.title)}</div>
                        <div class="chapter-meta">${hasVideo ? "章节视频已生成" : "未生成"}</div>
                    </div>
                    <div class="chapter-status ${hasVideo ? "completed" : "pending"}">${hasVideo ? "已完成" : "缺失"}</div>
                    ${hasVideo ? `
                        <a href="/api/workflow/download?workflow_id=${this.workflowId}&chapter_id=${chapter.chapter_id}"
                           class="btn btn-secondary"
                           target="_blank">下载</a>
                    ` : ""}
                </div>
            `;
        }).join("") || '<div class="empty-state">暂无可导出视频</div>';
    }

    async downloadAll() {
        for (const chapter of this.chapters) {
            if (!chapter.output_video) {
                continue;
            }
            const url = `/api/workflow/download?workflow_id=${this.workflowId}&chapter_id=${chapter.chapter_id}`;
            window.open(url, "_blank");
            await new Promise((resolve) => setTimeout(resolve, 300));
        }
    }

    setPrimaryButtonState(text) {
        const button = document.getElementById("parseNovelBtn");
        button.disabled = true;
        button.textContent = text;
    }

    resetPrimaryButtonState() {
        const button = document.getElementById("parseNovelBtn");
        button.disabled = false;
        button.textContent = "解析小说";
    }

    reset() {
        this.workflowId = null;
        this.novelId = null;
        this.chapters = [];
        this.storyboards = {};
        this.activeChapterFilter = "all";
        localStorage.removeItem("novelToVideo");
        this.renderChapters();
        this.renderStoryboard();
        this.renderPreview({});
        document.getElementById("exportList").innerHTML = "";
    }

    saveToStorage() {
        localStorage.setItem("novelToVideo", JSON.stringify({
            workflowId: this.workflowId,
            novelId: this.novelId,
            chapters: this.chapters,
            storyboards: this.storyboards,
            activeChapterFilter: this.activeChapterFilter
        }));
    }

    loadFromStorage() {
        const raw = localStorage.getItem("novelToVideo");
        if (!raw) {
            return;
        }

        try {
            const data = JSON.parse(raw);
            this.workflowId = data.workflowId || null;
            this.novelId = data.novelId || null;
            this.chapters = data.chapters || [];
            this.storyboards = data.storyboards || {};
            this.activeChapterFilter = data.activeChapterFilter || "all";
            this.renderChapters();
            this.renderStoryboard();
        } catch (error) {
            console.error("恢复本地工作流状态失败:", error);
        }
    }

    escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text || "";
        return div.innerHTML;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    window.novelToVideo = new NovelToVideo();
});
