class CelmonApp {
    constructor() {
        this.ws = null;
        this.tasks = new Map();
        this.selectedTaskId = null;
        this.viewMode = 'single'; // 'single' or 'tree'
        this.panelMode = 'args'; // 'args', 'kwargs', 'traceback'
        this.isConnected = false;

        this.init();
    }

    init() {
        this.setupEventListeners();
        this.connectWebSocket();
        this.loadInitialData();
    }

    setupEventListeners() {
        // View toggle buttons
        document.getElementById('single-view-btn').addEventListener('click', () => {
            this.setViewMode('single');
        });

        document.getElementById('tree-view-btn').addEventListener('click', () => {
            this.setViewMode('tree');
        });

        // Panel toggle buttons
        document.getElementById('args-btn').addEventListener('click', () => {
            this.setPanelMode('args');
        });

        document.getElementById('kwargs-btn').addEventListener('click', () => {
            this.setPanelMode('kwargs');
        });

        document.getElementById('traceback-btn').addEventListener('click', () => {
            this.setPanelMode('traceback');
        });

        // Panel collapse toggle
        document.getElementById('panel-toggle').addEventListener('click', () => {
            this.togglePanel();
        });

        // Keyboard shortcuts
        document.addEventListener('keydown', (e) => {
            if (e.key === '-') {
                this.setViewMode('single');
            } else if (e.key === '+') {
                this.setViewMode('tree');
            } else if (e.key === 'a') {
                this.setPanelMode('args');
            } else if (e.key === 'k') {
                this.setPanelMode('kwargs');
            } else if (e.key === 't') {
                this.setPanelMode('traceback');
            }
        });
    }

    connectWebSocket() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/ws`;

        this.ws = new WebSocket(wsUrl);

        this.ws.onopen = () => {
            console.log('WebSocket connected');
            this.setConnectionStatus(true);
        };

        this.ws.onmessage = (event) => {
            const message = JSON.parse(event.data);
            this.handleWebSocketMessage(message);
        };

        this.ws.onclose = () => {
            console.log('WebSocket disconnected');
            this.setConnectionStatus(false);

            // Reconnect after 3 seconds
            setTimeout(() => {
                this.connectWebSocket();
            }, 3000);
        };

        this.ws.onerror = (error) => {
            console.error('WebSocket error:', error);
            this.setConnectionStatus(false);
        };
    }

    handleWebSocketMessage(message) {
        switch (message.type) {
            case 'initial_data':
                this.loadTasks(message.data);
                break;
            case 'task_update':
                this.updateTask(message.data);
                break;
        }
    }

    async loadInitialData() {
        try {
            const response = await fetch('/api/tasks');
            const data = await response.json();
            this.loadTasks(data.tasks);
        } catch (error) {
            console.error('Failed to load initial data:', error);
        }
    }

    loadTasks(tasks) {
        this.tasks.clear();
        tasks.forEach(task => {
            this.tasks.set(task.uuid, task);
        });
        this.renderTasks();
        this.updateStats();
    }

    updateTask(task) {
        this.tasks.set(task.uuid, task);

        // Add animation class for new updates
        setTimeout(() => {
            const row = document.querySelector(`tr[data-uuid="${task.uuid}"]`);
            if (row) {
                row.classList.add('fade-in');
                setTimeout(() => row.classList.remove('fade-in'), 300);
            }
        }, 100);

        this.renderTasks();
        this.updateStats();

        // Auto-update panel if this task is selected
        if (this.selectedTaskId === task.uuid) {
            this.updatePanel(task);
        }

        // Auto-switch to traceback if there's an error and we're showing args
        if (task.state === 'FAILURE' && task.traceback && this.panelMode === 'args') {
            this.setPanelMode('traceback');
        }
    }

    renderTasks() {
        const tbody = document.getElementById('tasks-tbody');
        tbody.innerHTML = '';

        if (this.tasks.size === 0) {
            tbody.innerHTML = `
                <tr class="loading-row">
                    <td colspan="7">No tasks available</td>
                </tr>
            `;
            return;
        }

        const tasksArray = Array.from(this.tasks.values());

        if (this.viewMode === 'single') {
            this.renderSingleView(tbody, tasksArray);
        } else {
            this.renderTreeView(tbody, tasksArray);
        }
    }

    renderSingleView(tbody, tasks) {
        // Group tasks by UUID and show consolidated or tree based on completion
        const grouped = this.groupTasksByUuid(tasks);

        Object.entries(grouped).forEach(([uuid, taskGroup]) => {
            const latest = taskGroup[taskGroup.length - 1];
            const isCompleted = ['SUCCESS', 'FAILURE'].includes(latest.state);

            if (isCompleted) {
                // Show single consolidated row
                this.renderTaskRow(tbody, latest, false, false);
            } else {
                // Show tree for in-progress
                this.renderTaskRow(tbody, taskGroup[0], true, false); // Parent
                taskGroup.slice(1).forEach(task => {
                    this.renderTaskRow(tbody, task, false, true); // Children
                });
            }
        });
    }

    renderTreeView(tbody, tasks) {
        const grouped = this.groupTasksByUuid(tasks);

        Object.entries(grouped).forEach(([uuid, taskGroup]) => {
            this.renderTaskRow(tbody, taskGroup[0], true, false); // Parent
            taskGroup.slice(1).forEach(task => {
                this.renderTaskRow(tbody, task, false, true); // Children
            });
        });
    }

    renderTaskRow(tbody, task, isParent, isChild) {
        const row = document.createElement('tr');
        row.dataset.uuid = task.uuid;
        row.dataset.timestamp = task.timestamp;

        if (this.selectedTaskId === task.uuid) {
            row.classList.add('selected');
        }

        if (isParent) row.classList.add('tree-parent');
        if (isChild) row.classList.add('tree-child');

        row.addEventListener('click', () => {
            this.selectTask(task.uuid);
        });

        const uuid = isChild ? task.uuid.slice(-8) : task.uuid;
        const name = isChild ? `└─ ${task.state}` : task.name;
        const args = isParent ? this.formatCode(task.args) : '';
        const kwargs = isParent ? this.formatCode(task.kwargs) : '';

        row.innerHTML = `
            <td class="uuid-col ${isParent ? 'parent' : 'child'}">${uuid}</td>
            <td>${name}</td>
            <td class="args-col">${args}</td>
            <td class="kwargs-col">${kwargs}</td>
            <td>${this.renderStateBadge(task.state)}</td>
            <td>${this.formatTimestamp(task.timestamp)}</td>
            <td>${task.runtime || ''}</td>
        `;

        tbody.appendChild(row);
    }

    groupTasksByUuid(tasks) {
        const grouped = {};

        tasks.forEach(task => {
            if (!grouped[task.uuid]) {
                grouped[task.uuid] = [];
            }
            grouped[task.uuid].push(task);
        });

        // Sort each group by timestamp
        Object.keys(grouped).forEach(uuid => {
            grouped[uuid].sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
        });

        return grouped;
    }

    formatCode(code) {
        if (!code || code === '[]' || code === '{}') return '';
        return `<div>${this.escapeHtml(code)}</div>`;
    }

    renderStateBadge(state) {
        const className = state.toLowerCase();
        return `<span class="state-badge ${className}">${state}</span>`;
    }

    formatTimestamp(timestamp) {
        if (!timestamp) return '';
        const date = new Date(timestamp * 1000);
        return date.toLocaleString();
    }

    selectTask(uuid) {
        // Remove previous selection
        document.querySelectorAll('.tasks-table tbody tr').forEach(row => {
            row.classList.remove('selected');
        });

        // Add selection to new row
        const row = document.querySelector(`tr[data-uuid="${uuid}"]`);
        if (row) {
            row.classList.add('selected');
            this.selectedTaskId = uuid;

            const task = this.tasks.get(uuid);
            if (task) {
                this.updatePanel(task);
            }
        }
    }

    updatePanel(task) {
        const panelText = document.getElementById('panel-text');

        let content = '';
        switch (this.panelMode) {
            case 'args':
                content = task.args || 'No args';
                break;
            case 'kwargs':
                content = task.kwargs || 'No kwargs';
                break;
            case 'traceback':
                content = task.traceback || 'No traceback available';
                break;
        }

        panelText.textContent = content;
    }

    setViewMode(mode) {
        this.viewMode = mode;

        // Update buttons
        document.querySelectorAll('.toggle-btn').forEach(btn => btn.classList.remove('active'));
        document.getElementById(`${mode}-view-btn`).classList.add('active');

        this.renderTasks();
    }

    setPanelMode(mode) {
        this.panelMode = mode;

        // Update buttons
        document.querySelectorAll('.panel-btn').forEach(btn => btn.classList.remove('active'));
        document.getElementById(`${mode}-btn`).classList.add('active');

        // Update panel title
        document.getElementById('panel-title').textContent = mode.charAt(0).toUpperCase() + mode.slice(1);

        // Update panel content if task is selected
        if (this.selectedTaskId) {
            const task = this.tasks.get(this.selectedTaskId);
            if (task) {
                this.updatePanel(task);
            }
        }
    }

    togglePanel() {
        const panel = document.querySelector('.bottom-panel');
        const toggleBtn = document.getElementById('panel-toggle');

        panel.classList.toggle('collapsed');
        toggleBtn.textContent = panel.classList.contains('collapsed') ? '▼' : '▲';
    }

    setConnectionStatus(connected) {
        this.isConnected = connected;
        const indicator = document.getElementById('status-indicator');
        const text = document.getElementById('status-text');

        if (connected) {
            indicator.classList.remove('disconnected');
            indicator.classList.add('connected');
            text.textContent = 'Connected';
        } else {
            indicator.classList.remove('connected');
            indicator.classList.add('disconnected');
            text.textContent = 'Disconnected';
        }
    }

    updateStats() {
        const totalTasks = this.tasks.size;
        const failedTasks = Array.from(this.tasks.values()).filter(task => task.state === 'FAILURE').length;

        document.getElementById('task-count').textContent = `${totalTasks} tasks`;
        document.getElementById('failed-count').textContent = `${failedTasks} failed`;
    }

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
}

// Initialize app when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    new CelmonApp();
});