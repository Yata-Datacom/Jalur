/**
 * Jalur API 客户端
 */

// API 地址：默认同域 /api/v2（nginx 反代场景）；开发模式可用 localStorage.jalur_api_base 覆盖
const API_BASE = (localStorage.getItem('jalur_api_base') || window.location.origin) + '/api/v2';

class APIClient {
    constructor() {
        this.token = localStorage.getItem('jalur_token') || '';
        this.username = localStorage.getItem('jalur_username') || '';
    }

    /** 是否已登录（有 token） */
    get isLoggedIn() {
        return Boolean(this.token);
    }

    async request(endpoint, options = {}) {
        const url = `${API_BASE}${endpoint}`;
        const headers = {
            'Content-Type': 'application/json',
            ...options.headers,
        };

        if (this.token) {
            headers['Authorization'] = `Bearer ${this.token}`;
        }

        try {
            const response = await fetch(url, {
                ...options,
                headers,
            });

            // 401：token 过期/无效 → 清掉本地凭据，通知 UI 回登录页
            if (response.status === 401) {
                this.logout();
                window.dispatchEvent(new CustomEvent('jalur:unauthorized'));
                throw new Error('认证已过期，请重新登录');
            }

            if (!response.ok) {
                const body = await response.json().catch(() => ({}));
                throw new Error(body.detail || `HTTP ${response.status}: ${response.statusText}`);
            }

            return await response.json();
        } catch (error) {
            console.error('API 请求失败:', error);
            throw error;
        }
    }

    /** 登录：用 admin_token 口令铸造 JWT（对应后端 /auth/token） */
    async login(username, adminToken) {
        const response = await fetch(`${API_BASE}/auth/token`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, admin_token: adminToken }),
        });

        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || `登录失败：HTTP ${response.status}`);
        }

        const data = await response.json();
        this.token = data.access_token;
        this.username = data.username;
        localStorage.setItem('jalur_token', this.token);
        localStorage.setItem('jalur_username', this.username);
        return data;
    }

    /** 登出：清本地凭据（JWT 无状态，靠过期兜底） */
    logout() {
        this.token = '';
        this.username = '';
        localStorage.removeItem('jalur_token');
        localStorage.removeItem('jalur_username');
    }

    // 健康检查
    async health() {
        return this.request('/health');
    }

    // 设备统计
    async getDeviceStats() {
        return this.request('/devices/stats');
    }

    // 设备管理
    async getDevices(params = {}) {
        const query = new URLSearchParams(params).toString();
        return this.request(`/devices?${query}`);
    }

    async getDevice(host) {
        return this.request(`/devices/${host}`);
    }

    async addDevice(deviceData) {
        return this.request('/devices', {
            method: 'POST',
            body: JSON.stringify(deviceData),
        });
    }

    async deleteDevice(host) {
        return this.request(`/devices/${host}`, {
            method: 'DELETE',
        });
    }

    // 拓扑
    async getTopology() {
        return this.request('/topology');
    }

    async syncTopology() {
        return this.request('/topology/sync', {
            method: 'POST',
        });
    }

    // 意图
    async getIntents() {
        return this.request('/intents');
    }

    async planIntent(intentData) {
        return this.request('/intents/plan', {
            method: 'POST',
            body: JSON.stringify(intentData),
        });
    }

    async createPlan(intentData) {
        return this.request('/intents/create-plan', {
            method: 'POST',
            body: JSON.stringify(intentData),
        });
    }

    async deployIntent(deployData) {
        return this.request('/intents/deploy', {
            method: 'POST',
            body: JSON.stringify(deployData),
        });
    }

    async getRuns(limit = 50) {
        return this.request(`/intents/runs?limit=${limit}`);
    }

    // 流表计划（编译产物，非设备运行时流表）
    async getPolicies(limit = 200) {
        return this.request(`/policies?limit=${limit}`);
    }

    async validateOpenFlow(flows) {
        return this.request('/openflow/validate', {
            method: 'POST',
            body: JSON.stringify({ flows }),
        });
    }

    // 任务状态
    async getTask(taskId) {
        return this.request(`/tasks/${encodeURIComponent(taskId)}`);
    }

    async listTasks(limit = 50) {
        return this.request(`/tasks?limit=${limit}`);
    }

    // 系统信息
    async getSystemInfo() {
        return this.request('/system/info');
    }

    async getChangeWindowStatus() {
        return this.request('/system/change-window');
    }
}

// 全局 API 客户端实例
const api = new APIClient();
