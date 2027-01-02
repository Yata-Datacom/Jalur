/**
 * Jalur Web Frontend 主应用
 *
 * 安全约定：所有来自 API 的数据一律经 esc() 转义后再插入 HTML；
 * 交互按钮用事件委托 + dataset，不在 HTML 里拼 onclick 字符串。
 */

/** HTML 转义（防存储型 XSS：API 返回的 host/hostname 等可能含标签或引号）。 */
function esc(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

class JalurApp {
    constructor() {
        this.currentPage = 'dashboard';
        this.init();
    }

    init() {
        this.setupNavigation();
        this.setupAuth();
        this.checkAPIStatus();

        if (api.isLoggedIn) {
            this.showApp();
            this.loadPage('dashboard');
        } else {
            this.showLogin();
        }

        // 每 30 秒检查一次 API 状态
        setInterval(() => this.checkAPIStatus(), 30000);
    }

    /** 认证相关：登录表单、登出、401 回跳 */
    setupAuth() {
        const overlay = document.getElementById('login-overlay');
        const form = document.getElementById('login-form');
        const errorEl = document.getElementById('login-error');
        const submitBtn = document.getElementById('login-submit');

        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('login-username').value.trim();
            const adminToken = document.getElementById('login-admin-token').value;

            errorEl.style.display = 'none';
            submitBtn.disabled = true;
            submitBtn.textContent = '登录中...';

            try {
                await api.login(username, adminToken);
                overlay.style.display = 'none';
                this.showApp();
                this.loadPage('dashboard');
            } catch (error) {
                errorEl.textContent = error.message;
                errorEl.style.display = 'block';
            } finally {
                submitBtn.disabled = false;
                submitBtn.textContent = '登录';
            }
        });

        document.getElementById('btn-logout').addEventListener('click', () => {
            api.logout();
            this.showLogin();
        });

        // 任何请求收到 401 → 回登录页
        window.addEventListener('jalur:unauthorized', () => {
            this.showLogin();
        });
    }

    showLogin() {
        document.getElementById('login-overlay').style.display = 'flex';
        document.getElementById('app').style.display = 'none';
    }

    showApp() {
        document.getElementById('login-overlay').style.display = 'none';
        document.getElementById('app').style.display = 'flex';
        document.getElementById('user-info').textContent = api.username || '';
        this.loadSystemVersion();
    }

    /** 加载系统版本信息（侧边栏底部显示） */
    async loadSystemVersion() {
        try {
            const info = await api.getSystemInfo();
            const el = document.getElementById('app-version');
            if (el && info.version) {
                el.textContent = `v${info.version}`;
            }
        } catch {
            // 版本加载失败不影响使用
        }
    }

    setupNavigation() {
        const navItems = document.querySelectorAll('.nav-item');
        navItems.forEach(item => {
            item.addEventListener('click', (e) => {
                e.preventDefault();
                const page = item.dataset.page;
                this.navigateTo(page);
            });
        });
    }

    navigateTo(page) {
        // 更新导航状态
        document.querySelectorAll('.nav-item').forEach(item => {
            item.classList.remove('active');
        });
        document.querySelector(`[data-page="${page}"]`).classList.add('active');

        // 更新页面标题
        const titles = {
            dashboard: '总览',
            devices: '设备管理',
            topology: '拓扑',
            intents: '意图下发',
            flows: '流表清单',
            events: '事件日志',
        };
        document.getElementById('page-title').textContent = titles[page] || page;

        // 加载页面内容
        this.loadPage(page);
    }

    async checkAPIStatus() {
        const statusBadge = document.getElementById('api-status');
        try {
            await api.health();
            statusBadge.textContent = 'API: 在线';
            statusBadge.className = 'status-badge online';
        } catch (error) {
            statusBadge.textContent = 'API: 离线';
            statusBadge.className = 'status-badge offline';
        }
    }

    async loadPage(page) {
        // 切换页面前清理拓扑可视化（移除 resize 监听器）
        if (this.topologyViz && page !== 'topology') {
            this.topologyViz.destroy();
            this.topologyViz = null;
        }
        
        this.currentPage = page;
        const content = document.getElementById('content');
        content.innerHTML = '<div class="loading">加载中...</div>';

        try {
            switch (page) {
                case 'dashboard':
                    await this.loadDashboard(content);
                    break;
                case 'devices':
                    await this.loadDevices(content);
                    break;
                case 'topology':
                    await this.loadTopology(content);
                    break;
            case 'intents':
                await this.loadIntents(content);
                break;
            case 'flows':
                await this.loadFlows(content);
                break;
            case 'events':
                await this.loadEvents(content);
                break;
                default:
                    content.innerHTML = '<div class="loading">页面不存在</div>';
            }
        } catch (error) {
            content.textContent = '';
            const div = document.createElement('div');
            div.className = 'loading';
            div.textContent = `加载失败：${error.message}`;
            content.appendChild(div);
        }
    }

    /** 状态徽章：unknown 用中性色，不误导成 offline */
    statusBadge(status) {
        const cls = status === 'online' ? 'online' : (status === 'offline' ? 'offline' : 'unknown');
        return `<span class="status-badge ${cls}">${esc(status || 'unknown')}</span>`;
    }

    async loadDashboard(container) {
        try {
            const [devicesData, deviceStats, topologyData, runsData] = await Promise.all([
                api.getDevices(),
                api.getDeviceStats(),
                api.getTopology(),
                api.getRuns(5).catch(() => ({ runs: [] })),
            ]);

            const stats = deviceStats.stats || {};
            const byVendor = Object.entries(stats.by_vendor || {})
                .map(([v, c]) => `${esc(v)}: ${c}`).join(' · ') || '-';

            container.innerHTML = `
                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="stat-value">${stats.total || 0}</div>
                        <div class="stat-label">设备总数</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value" style="color: var(--success-color);">${stats.online || 0}</div>
                        <div class="stat-label">在线</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value" style="color: var(--danger-color);">${stats.offline || 0}</div>
                        <div class="stat-label">离线</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${topologyData.nodes?.length || 0}</div>
                        <div class="stat-label">拓扑节点</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${topologyData.edges?.length || 0}</div>
                        <div class="stat-label">链路数量</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value" style="font-size: 14px;">${byVendor}</div>
                        <div class="stat-label">厂商分布</div>
                    </div>
                </div>

                <div class="dashboard-row">
                    <div class="card" style="flex: 1;">
                        <div class="card-header">
                            最近设备
                            <button class="btn btn-sm" onclick="app.navigateTo('devices')">查看全部</button>
                        </div>
                        <table>
                            <thead>
                                <tr><th>主机</th><th>名称</th><th>厂商</th><th>状态</th></tr>
                            </thead>
                            <tbody>
                                ${(devicesData.devices || []).slice(0, 5).map(device => `
                                    <tr>
                                        <td>${esc(device.host)}</td>
                                        <td>${esc(device.hostname)}</td>
                                        <td>${esc(device.vendor)}</td>
                                        <td>${this.statusBadge(device.status)}</td>
                                    </tr>
                                `).join('') || '<tr><td colspan="4">暂无设备</td></tr>'}
                            </tbody>
                        </table>
                    </div>

                    <div class="card" style="flex: 1;">
                        <div class="card-header">
                            最近运行
                            <button class="btn btn-sm" onclick="app.navigateTo('intents')">意图管理</button>
                        </div>
                        <table>
                            <thead>
                                <tr><th>时间</th><th>设备</th><th>状态</th></tr>
                            </thead>
                            <tbody>
                                ${(runsData.runs || []).map(run => `
                                    <tr>
                                        <td>${esc(run.time || '-')}</td>
                                        <td>${esc(run.device || run.host || '-')}</td>
                                        <td>${this.runStateBadge(run.state)}</td>
                                    </tr>
                                `).join('') || '<tr><td colspan="3">暂无运行记录</td></tr>'}
                            </tbody>
                        </table>
                    </div>
                </div>

                <div class="card">
                    <div class="card-header">快捷操作</div>
                    <div class="quick-actions">
                        <button class="btn btn-primary" onclick="app.navigateTo('devices'); setTimeout(() => app.showAddDeviceForm(), 100);">+ 添加设备</button>
                        <button class="btn" onclick="app.navigateTo('topology'); setTimeout(() => app.syncTopology(), 100);"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20 4v5h-5" /></svg>同步拓扑</button>
                        <button class="btn" onclick="app.navigateTo('intents');"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="7.5" /><circle cx="12" cy="12" r="2.8" /><path d="M12 2.5v3.5M12 18v3.5M2.5 12H6M18 12h3.5" /></svg>意图下发</button>
                        <a class="btn" href="/docs" target="_blank"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 4.5h11a2 2 0 0 1 2 2V20H7a2 2 0 0 1-2-2z" /><path d="M9 8.5h6M9 12h6" /></svg>API 文档</a>
                    </div>
                </div>
            `;
        } catch (error) {
            throw new Error(`加载总览失败：${error.message}`);
        }
    }

    async loadDevices(container) {
        try {
            const data = await api.getDevices();
            this._allDevices = data.devices || [];

            container.innerHTML = `
                <div class="card">
                    <div class="card-header">
                        设备列表
                        <div class="header-actions-inline">
                            <input type="text" id="device-search" class="search-input" placeholder="搜索主机/名称/厂商...">
                            <button class="btn btn-primary" id="btn-add-device">+ 添加设备</button>
                        </div>
                    </div>
                    <table id="device-table">
                        <thead>
                            <tr>
                                <th>主机</th>
                                <th>名称</th>
                                <th>厂商</th>
                                <th>角色</th>
                                <th>状态</th>
                                <th>操作</th>
                            </tr>
                        </thead>
                        <tbody id="device-tbody">
                            ${this.renderDeviceRows(this._allDevices)}
                        </tbody>
                    </table>
                </div>
            `;

            // 搜索过滤
            const searchInput = container.querySelector('#device-search');
            searchInput.addEventListener('input', () => {
                const q = searchInput.value.toLowerCase().trim();
                const filtered = q ? this._allDevices.filter(d =>
                    (d.host || '').toLowerCase().includes(q) ||
                    (d.hostname || '').toLowerCase().includes(q) ||
                    (d.vendor || '').toLowerCase().includes(q)
                ) : this._allDevices;
                container.querySelector('#device-tbody').innerHTML = this.renderDeviceRows(filtered);
                this.bindDeviceRowEvents(container);
            });

            // 事件委托：删除/详情按钮
            this.bindDeviceRowEvents(container);
            const addBtn = container.querySelector('#btn-add-device');
            if (addBtn) addBtn.addEventListener('click', () => this.showAddDeviceForm());
        } catch (error) {
            throw new Error(`加载设备列表失败：${error.message}`);
        }
    }

    /** 渲染设备表格行（供搜索过滤复用） */
    renderDeviceRows(devices) {
        if (!devices.length) return '<tr><td colspan="6">暂无设备</td></tr>';
        return devices.map(device => `
            <tr>
                <td>${esc(device.host)}</td>
                <td>${esc(device.hostname)}</td>
                <td>${esc(device.vendor)}</td>
                <td>${esc(device.role) || '-'}</td>
                <td>${this.statusBadge(device.status)}</td>
                <td>
                    <button class="btn btn-sm btn-device-detail" data-host="${esc(device.host)}">详情</button>
                    <button class="btn btn-sm btn-danger btn-delete-device" data-host="${esc(device.host)}">删除</button>
                </td>
            </tr>`).join('');
    }

    /** 绑定设备行事件（详情/删除按钮） */
    bindDeviceRowEvents(container) {
        container.querySelectorAll('.btn-delete-device').forEach(btn => {
            btn.addEventListener('click', () => this.deleteDevice(btn.dataset.host));
        });
        container.querySelectorAll('.btn-device-detail').forEach(btn => {
            btn.addEventListener('click', () => this.showDeviceDetail(btn.dataset.host));
        });
    }

    async loadTopology(container) {
        try {
            const data = await api.getTopology();

            container.innerHTML = `
                <div class="card">
                    <div class="card-header">
                        网络拓扑
                        <button class="btn btn-primary" id="btn-sync-topology">同步拓扑</button>
                        <button class="btn" id="btn-reset-view" style="margin-left: 10px;">重置视图</button>
                    </div>
                    <div id="topology-graph" style="height: 600px; position: relative;">
                        <div class="loading">加载中...</div>
                    </div>
                    <div style="margin-top: 10px; color: var(--text-secondary); font-size: 12px;">
                        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5M12 7.8h.01" /></svg>提示：鼠标滚轮缩放，拖拽平移 | 节点数：${data.nodes?.length || 0}，链路数：${data.edges?.length || 0}
                    </div>
                </div>
            `;

            // 初始化拓扑可视化（先清掉占位的“加载中”）
            const placeholder = container.querySelector('#topology-graph .loading');
            if (placeholder) placeholder.remove();
            this.topologyViz = new TopologyVisualizer('topology-graph');
            this.topologyViz.setData(data.nodes, data.edges);

            container.querySelector('#btn-sync-topology')
                .addEventListener('click', () => this.syncTopology());
            container.querySelector('#btn-reset-view')
                .addEventListener('click', () => this.topologyViz.reset());
        } catch (error) {
            throw new Error(`加载拓扑失败：${error.message}`);
        }
    }

    async loadIntents(container) {
        try {
            const [intentData, deviceData] = await Promise.all([
                api.getIntents(),
                api.getDevices(),
            ]);
            this._cachedIntents = intentData.intents || [];
            this._cachedDevices = deviceData.devices || [];

            container.innerHTML = `
                <div class="card">
                    <div class="card-header">
                        可用意图
                        <div class="header-actions-inline">
                            <input type="text" id="intent-search" class="search-input" placeholder="搜索意图名称/描述...">
                            <button class="btn" id="btn-show-runs">运行历史</button>
                        </div>
                    </div>
                    <table id="intent-table">
                        <thead>
                            <tr>
                                <th>意图名称</th>
                                <th>描述</th>
                                <th>风险</th>
                                <th>参数</th>
                                <th>操作</th>
                            </tr>
                        </thead>
                        <tbody id="intent-tbody">
                            ${this.renderIntentRows(this._cachedIntents)}
                        </tbody>
                    </table>
                </div>
                <div class="card" id="runs-card" style="display: none;">
                    <div class="card-header">运行历史</div>
                    <div id="runs-list"><div class="loading">加载中...</div></div>
                </div>
            `;

            // 搜索过滤
            const searchInput = container.querySelector('#intent-search');
            searchInput.addEventListener('input', () => {
                const q = searchInput.value.toLowerCase().trim();
                const filtered = q ? this._cachedIntents.filter(i =>
                    (i.name || '').toLowerCase().includes(q) ||
                    (i.description || '').toLowerCase().includes(q) ||
                    (i.key || '').toLowerCase().includes(q)
                ) : this._cachedIntents;
                container.querySelector('#intent-tbody').innerHTML = this.renderIntentRows(filtered);
                this.bindIntentRowEvents(container);
            });

            this.bindIntentRowEvents(container);
            container.querySelector('#btn-show-runs').addEventListener('click', () => this.toggleRuns());
        } catch (error) {
            throw new Error(`加载意图列表失败：${error.message}`);
        }
    }

    riskBadge(risk) {
        const cls = { low: 'online', medium: 'warning', high: 'offline' }[risk] || '';
        return `<span class="status-badge ${cls}">${esc(risk || '-')}</span>`;
    }

    /** 渲染意图表格行（供搜索过滤复用） */
    renderIntentRows(intents) {
        if (!intents.length) return '<tr><td colspan="5">暂无可用意图</td></tr>';
        return intents.map(intent => `
            <tr>
                <td>${esc(intent.name)}</td>
                <td>${esc(intent.description)}</td>
                <td>${this.riskBadge(intent.risk)}</td>
                <td>${(intent.params || []).map(p => esc(p.label || p.name || p)).join(', ') || '-'}</td>
                <td>
                    <button class="btn btn-primary btn-plan-intent" data-key="${esc(intent.key)}" data-deployable="${intent.deployable ? '1' : '0'}">
                        ${intent.deployable ? '预演并准备下发' : '预演'}
                    </button>
                </td>
            </tr>`).join('');
    }

    /** 绑定意图行事件（预演按钮） */
    bindIntentRowEvents(container) {
        container.querySelectorAll('.btn-plan-intent').forEach(btn => {
            btn.addEventListener('click', () => {
                const deployable = btn.dataset.deployable === '1';
                this.showPlanForm(btn.dataset.key, deployable);
            });
        });
    }

    /** 预演表单：动态参数 + 设备多选 */
    showPlanForm(intentKey, deployable) {
        const intent = this._cachedIntents.find(i => i.key === intentKey);
        if (!intent) return;

        const existing = document.getElementById('plan-modal');
        if (existing) existing.remove();

        const paramFields = (intent.params || []).map(p => {
            const name = p.name || p;
            const label = p.label || name;
            const required = p.required !== false;
            const def = p.default || '';
            return `
                <div class="form-group">
                    <label>${esc(label)}${required ? ' *' : ''}</label>
                    <input type="text" data-param="${esc(name)}" value="${esc(def)}" ${required ? 'required' : ''}>
                </div>`;
        }).join('');

        const deviceOptions = this._cachedDevices.map(d => `
            <label class="checkbox-label">
                <input type="checkbox" data-device="${esc(d.host)}" checked>
                ${esc(d.hostname || d.host)} <span class="text-secondary">(${esc(d.vendor)})</span>
            </label>`).join('');

        const submitLabel = deployable ? '预演并准备下发' : '预演（仅预览）';

        const modal = document.createElement('div');
        modal.id = 'plan-modal';
        modal.className = 'modal-overlay';
        modal.innerHTML = `
            <div class="modal-card" style="max-width: 520px;">
                <h3>预演：${esc(intent.name)}</h3>
                <p class="text-secondary" style="margin: 0 0 16px;">${esc(intent.description)}</p>
                ${!deployable ? '<p class="text-secondary" style="font-size:12px;margin:0 0 12px;"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4.5 21 19.5H3z" /><path d="M12 10v4.2M12 17h.01" /></svg>此意图仅支持预览，不支持直接下发</p>' : ''}
                <form id="plan-form">
                    ${paramFields}
                    <div class="form-group">
                        <label>目标设备</label>
                        <div class="checkbox-list">${deviceOptions || '<span class="text-secondary">暂无设备</span>'}</div>
                    </div>
                    <div class="form-error" id="plan-error" style="display: none;"></div>
                    <div class="modal-actions">
                        <button type="button" class="btn" id="plan-cancel">取消</button>
                        <button type="submit" class="btn btn-primary">${submitLabel}</button>
                    </div>
                </form>
            </div>
        `;
        document.body.appendChild(modal);

        modal.querySelector('#plan-cancel').addEventListener('click', () => modal.remove());
        modal.addEventListener('click', (e) => { if (e.target === modal) modal.remove(); });

        modal.querySelector('#plan-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const errorEl = modal.querySelector('#plan-error');
            const params = {};
            modal.querySelectorAll('[data-param]').forEach(input => {
                params[input.dataset.param] = input.value.trim();
            });
            const deviceHosts = [];
            modal.querySelectorAll('[data-device]:checked').forEach(cb => {
                deviceHosts.push(cb.dataset.device);
            });

            if (!deviceHosts.length) {
                errorEl.textContent = '请至少选择一台设备';
                errorEl.style.display = 'block';
                return;
            }

            try {
                let result;
                if (deployable) {
                    // controller 意图：创建真实运行记录（可下发）
                    result = await api.createPlan({ intent_key: intentKey, params, device_hosts: deviceHosts });
                } else {
                    // catalog 意图：轻量预览（不创建运行记录）
                    result = await api.planIntent({ intent_key: intentKey, params, device_hosts: deviceHosts });
                }
                modal.remove();
                this.showPlanResult(result, deployable);
            } catch (error) {
                errorEl.textContent = error.message;
                errorEl.style.display = 'block';
            }
        });
    }

    /** 计划结果展示：deployable 显示下发按钮，preview-only 仅展示命令 */
    showPlanResult(result, deployable) {
        const content = document.getElementById('content');

        // controller 意图返回 runs（有 id）；catalog 意图返回 plan（无 id）
        const runs = result.runs || [];
        const planEntries = result.plan || [];
        const skipped = result.skipped || [];

        if (!runs.length && !planEntries.length && !skipped.length) {
            alert('没有生成任何计划（可能所有设备都被跳过）');
            return;
        }

        let itemsHtml = '';
        if (runs.length) {
            itemsHtml = runs.map(run => `
                <div class="plan-run-card">
                    <div class="plan-run-header">
                        <strong>${esc(run.device || run.host)}</strong>
                        <span class="text-secondary">${esc(run.vendor)} · ${esc(run.intent_title || run.intent_key)}</span>
                        ${this.riskBadge(run.risk)}
                        <span class="status-badge">${esc(run.state)}</span>
                    </div>
                    <pre class="plan-commands">${(run.commands || []).map(c => esc(c)).join('\n')}</pre>
                </div>`).join('');
        } else {
            itemsHtml = planEntries.map(entry => `
                <div class="plan-run-card">
                    <div class="plan-run-header">
                        <strong>${esc(entry.device || entry.host)}</strong>
                        <span class="text-secondary">${esc(entry.vendor)}</span>
                    </div>
                    <pre class="plan-commands">${(entry.commands || []).map(c => esc(c)).join('\n')}</pre>
                </div>`).join('');
        }

        const skippedHtml = skipped.length ? `
            <div class="card">
                <div class="card-header">跳过的设备</div>
                <ul>${skipped.map(s => `<li>${esc(s)}</li>`).join('')}</ul>
            </div>` : '';

        const deployBtnHtml = (deployable && runs.length)
            ? `<button class="btn btn-primary" id="btn-deploy-plan">确认下发（${runs.length} 台）</button>`
            : '';

        content.innerHTML = `
            <div class="card">
                <div class="card-header">
                    ${deployable ? '运行计划' : '预览结果'}
                    <div>
                        ${deployBtnHtml}
                        <button class="btn" id="btn-back-intents">返回列表</button>
                    </div>
                </div>
                ${itemsHtml}
            </div>
            ${skippedHtml}
        `;

        content.querySelector('#btn-back-intents').addEventListener('click', () => this.loadPage('intents'));

        const deployBtn = content.querySelector('#btn-deploy-plan');
        if (deployBtn) {
            deployBtn.addEventListener('click', () => {
                const runIds = runs.map(r => r.id).filter(Boolean);
                this.deployPlan(runIds);
            });
        }
    }

    /** 下发计划：调 deploy → 轮询任务 */
    async deployPlan(runIds) {
        if (!confirm(`确定要下发 ${runIds.length} 条运行记录吗？`)) return;

        try {
            const result = await api.deployIntent({ run_ids: runIds });
            alert('下发已提交，正在执行...');
            this.pollTask(result.task_id, (task) => {
                if (task.state === 'completed') {
                    alert('下发完成');
                } else {
                    alert(`下发失败：${task.error || '未知错误'}`);
                }
                this.loadPage('intents');
            });
        } catch (error) {
            alert(`下发失败：${error.message}`);
        }
    }

    /** 切换运行历史显示 */
    async toggleRuns() {
        const card = document.getElementById('runs-card');
        if (!card) return;

        if (card.style.display === 'none') {
            card.style.display = 'block';
            const listEl = document.getElementById('runs-list');
            listEl.innerHTML = '<div class="loading">加载中...</div>';
            try {
                const data = await api.getRuns(20);
                const runs = data.runs || [];
                if (!runs.length) {
                    listEl.innerHTML = '<p class="text-secondary">暂无运行记录</p>';
                    return;
                }
                listEl.innerHTML = `
                    <table>
                        <thead><tr><th>时间</th><th>设备</th><th>意图</th><th>状态</th><th>错误</th></tr></thead>
                        <tbody>
                            ${runs.map(run => `
                                <tr>
                                    <td>${esc(run.time || '-')}</td>
                                    <td>${esc(run.device || run.host || '-')}</td>
                                    <td>${esc(run.intent_title || run.intent_key || '-')}</td>
                                    <td>${this.runStateBadge(run.state)}</td>
                                    <td>${esc(run.error || '-')}</td>
                                </tr>`).join('')}
                        </tbody>
                    </table>`;
            } catch (error) {
                listEl.innerHTML = `<p class="form-error">加载失败：${esc(error.message)}</p>`;
            }
        } else {
            card.style.display = 'none';
        }
    }

    runStateBadge(state) {
        const map = {
            deployed: 'online', verified: 'online', failed: 'offline',
            planned: '', compiled: '', approved: '', deploying: '',
            rolled_back: '', rollback_blocked: '',
        };
        return `<span class="status-badge ${map[state] || ''}">${esc(state || '-')}</span>`;
    }

    async loadEvents(container) {
        container.innerHTML = `
            <div class="card">
                <div class="card-header">
                    事件日志
                    <div class="header-actions-inline">
                        <select id="event-filter" class="filter-select">
                            <option value="">全部级别</option>
                            <option value="info">Info</option>
                            <option value="warning">Warning</option>
                            <option value="error">Error</option>
                        </select>
                        <input type="text" id="event-search" class="search-input" placeholder="搜索事件内容...">
                        <span class="status-badge" id="ws-status">WS: 未连接</span>
                    </div>
                </div>
                <div id="event-list" class="event-list">
                    <div class="loading">加载历史事件中...</div>
                </div>
            </div>
        `;
        
        // 加载历史事件
        await this.loadEventHistory();
        
        // 绑定过滤和搜索事件
        const filterSelect = container.querySelector('#event-filter');
        const searchInput = container.querySelector('#event-search');
        
        filterSelect.addEventListener('change', () => this.filterEvents());
        searchInput.addEventListener('input', () => this.filterEvents());
        
        this.connectEventsWS();
    }
    
    /** 加载历史事件（从后端 EventBus.history） */
    async loadEventHistory() {
        const eventList = document.getElementById('event-list');
        try {
            // 走统一的 API 客户端：自动带 Bearer token，401 时回登录页
            const data = await api.request('/events?limit=100');
            const events = data.events || [];
            
            eventList.innerHTML = '';
            
            if (events.length === 0) {
                eventList.innerHTML = '<div class="loading">暂无历史事件</div>';
                return;
            }
            
            // 渲染历史事件（按时间倒序）
            events.reverse().forEach(event => {
                this.renderEventItem(event);
            });
            
        } catch (error) {
            console.error('加载历史事件失败:', error);
            eventList.innerHTML = `<div class="loading">加载历史事件失败: ${esc(error.message)}</div>`;
        }
    }
    
    /** 渲染单个事件项 */
    renderEventItem(msg) {
        const eventList = document.getElementById('event-list');
        if (!eventList) return;
        
        // 首条消息到达时清掉占位
        const placeholder = eventList.querySelector('.loading');
        if (placeholder) placeholder.remove();
        
        const item = document.createElement('div');
        const severity = msg.severity || 'info';
        item.className = `event-item event-${severity}`;
        item.dataset.severity = severity;
        item.dataset.type = msg.type || msg.event || 'event';
        
        const time = msg.ts ? new Date(msg.ts * 1000).toLocaleTimeString() : new Date().toLocaleTimeString();
        const type = msg.type || msg.event || 'event';
        const message = msg.message || JSON.stringify(msg.data ?? msg);
        
        item.innerHTML = `
            <span class="event-time">${esc(time)}</span>
            <span class="event-severity badge-${severity}">${esc(severity.toUpperCase())}</span>
            <span class="event-type">${esc(type)}</span>
            <span class="event-body">${esc(message)}</span>
        `;
        
        eventList.prepend(item);
        
        // 最多保留 200 条
        while (eventList.children.length > 200) {
            eventList.lastChild.remove();
        }
    }
    
    /** 过滤事件（按严重级别和搜索文本） */
    filterEvents() {
        const filterSelect = document.getElementById('event-filter');
        const searchInput = document.getElementById('event-search');
        const eventList = document.getElementById('event-list');
        
        if (!filterSelect || !searchInput || !eventList) return;
        
        const severityFilter = filterSelect.value;
        const searchText = searchInput.value.toLowerCase().trim();
        
        const items = eventList.querySelectorAll('.event-item');
        
        items.forEach(item => {
            const itemSeverity = item.dataset.severity || 'info';
            const itemText = item.textContent.toLowerCase();
            
            let show = true;
            
            // 严重级别过滤
            if (severityFilter && itemSeverity !== severityFilter) {
                show = false;
            }
            
            // 搜索文本过滤
            if (searchText && !itemText.includes(searchText)) {
                show = false;
            }
            
            item.style.display = show ? '' : 'none';
        });
    }

    /** WebSocket 实时事件：token 走 query param（后端 /ws/events?token=…） */
    connectEventsWS() {
        if (this._ws && this._ws.readyState === WebSocket.OPEN) return;

        const wsStatus = document.getElementById('ws-status');
        const eventList = document.getElementById('event-list');
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        // API 基址可能指向独立后端（localStorage.jalur_api_base），WS 地址跟随它
        const apiBase = localStorage.getItem('jalur_api_base') || window.location.origin;
        const wsUrl = `${proto}//${apiBase.replace(/^https?:\/\//, '')}/ws/events?token=${encodeURIComponent(api.token)}`;

        try {
            this._ws = new WebSocket(wsUrl);
        } catch (error) {
            wsStatus.textContent = 'WS: 地址无效';
            return;
        }

        this._ws.onopen = () => {
            wsStatus.textContent = 'WS: 已连接';
            wsStatus.className = 'status-badge online';
        };

        this._ws.onmessage = (event) => {
            let msg;
            try {
                msg = JSON.parse(event.data);
            } catch {
                msg = { type: 'raw', data: event.data };
            }
            
            // 使用新的渲染方法
            this.renderEventItem(msg);
        };

        this._ws.onclose = () => {
            wsStatus.textContent = 'WS: 已断开';
            wsStatus.className = 'status-badge offline';
        };

        this._ws.onerror = () => {
            wsStatus.textContent = 'WS: 连接错误';
            wsStatus.className = 'status-badge offline';
        };
    }

    // 设备操作
    showAddDeviceForm() {
        const existing = document.getElementById('add-device-modal');
        if (existing) existing.remove();

        const modal = document.createElement('div');
        modal.id = 'add-device-modal';
        modal.className = 'modal-overlay';
        modal.innerHTML = `
            <div class="modal-card">
                <h3>添加设备</h3>
                <form id="add-device-form">
                    <div class="form-group">
                        <label for="dev-host">主机地址 *</label>
                        <input type="text" id="dev-host" required placeholder="192.168.1.1">
                    </div>
                    <div class="form-group">
                        <label for="dev-vendor">厂商 *</label>
                        <select id="dev-vendor" required>
                            <option value="huawei">Huawei</option>
                            <option value="cisco">Cisco</option>
                            <option value="h3c">H3C</option>
                            <option value="juniper">Juniper</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="dev-hostname">显示名</label>
                        <input type="text" id="dev-hostname" placeholder="core-sw-01">
                    </div>
                    <div class="form-group">
                        <label for="dev-role">角色</label>
                        <select id="dev-role">
                            <option value="">（无）</option>
                            <option value="spine">spine</option>
                            <option value="leaf">leaf</option>
                            <option value="border">border</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="dev-username">SSH 用户名</label>
                        <input type="text" id="dev-username" autocomplete="off">
                    </div>
                    <div class="form-group">
                        <label for="dev-password">SSH 密码</label>
                        <input type="password" id="dev-password" autocomplete="new-password">
                    </div>
                    <div class="form-error" id="add-device-error" style="display: none;"></div>
                    <div class="modal-actions">
                        <button type="button" class="btn" id="add-device-cancel">取消</button>
                        <button type="submit" class="btn btn-primary">添加</button>
                    </div>
                </form>
            </div>
        `;
        document.body.appendChild(modal);

        modal.querySelector('#add-device-cancel').addEventListener('click', () => modal.remove());
        modal.addEventListener('click', (e) => { if (e.target === modal) modal.remove(); });

        modal.querySelector('#add-device-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const errorEl = modal.querySelector('#add-device-error');
            const payload = {
                host: modal.querySelector('#dev-host').value.trim(),
                vendor: modal.querySelector('#dev-vendor').value,
                hostname: modal.querySelector('#dev-hostname').value.trim(),
                role: modal.querySelector('#dev-role').value,
                username: modal.querySelector('#dev-username').value,
                password: modal.querySelector('#dev-password').value,
            };

            try {
                const result = await api.addDevice(payload);
                modal.remove();
                if (result.warning) {
                    alert(`设备已添加，但注意：${result.warning}`);
                }
                this.loadPage('devices');
            } catch (error) {
                errorEl.textContent = error.message;
                errorEl.style.display = 'block';
            }
        });
    }

    async deleteDevice(host) {
        if (!confirm(`确定要删除设备 ${host} 吗？`)) {
            return;
        }

        try {
            await api.deleteDevice(host);
            alert('设备删除成功');
            this.loadPage('devices');
        } catch (error) {
            alert(`删除失败：${error.message}`);
        }
    }

    /** 设备详情模态框：基本信息 + SNMP 健康指标 */
    async showDeviceDetail(host) {
        const existing = document.getElementById('device-detail-modal');
        if (existing) existing.remove();

        const modal = document.createElement('div');
        modal.id = 'device-detail-modal';
        modal.className = 'modal-overlay';
        modal.innerHTML = `
            <div class="modal-card" style="max-width: 500px;">
                <h3>设备详情</h3>
                <div id="device-detail-content"><div class="loading">加载中...</div></div>
                <div class="modal-actions">
                    <button type="button" class="btn" id="device-detail-close">关闭</button>
                </div>
            </div>
        `;
        document.body.appendChild(modal);

        modal.querySelector('#device-detail-close').addEventListener('click', () => modal.remove());
        modal.addEventListener('click', (e) => { if (e.target === modal) modal.remove(); });

        const contentEl = modal.querySelector('#device-detail-content');

        try {
            // 获取设备详情（含 SNMP 探测）
            const data = await api.getDevice(host);
            const device = data.device || {};

            let healthHtml = '';
            if (device.health && device.health.ok) {
                const h = device.health;
                healthHtml = `
                    <div class="detail-section">
                        <h4>SNMP 健康指标</h4>
                        <div class="detail-grid">
                            ${h.cpu_util !== undefined ? `<div class="detail-item"><span class="detail-label">CPU</span><span class="detail-value">${h.cpu_util}%</span></div>` : ''}
                            ${h.mem_util !== undefined ? `<div class="detail-item"><span class="detail-label">内存</span><span class="detail-value">${h.mem_util}%</span></div>` : ''}
                            ${h.uptime_hours !== undefined ? `<div class="detail-item"><span class="detail-label">运行时间</span><span class="detail-value">${h.uptime_hours}h</span></div>` : ''}
                        </div>
                    </div>`;
            } else {
                healthHtml = '<p class="text-secondary">SNMP 探测未返回数据（设备可能不支持或 community 错误）</p>';
            }

            contentEl.innerHTML = `
                <div class="detail-section">
                    <h4>基本信息</h4>
                    <div class="detail-grid">
                        <div class="detail-item"><span class="detail-label">主机</span><span class="detail-value">${esc(device.host)}</span></div>
                        <div class="detail-item"><span class="detail-label">名称</span><span class="detail-value">${esc(device.hostname || '-')}</span></div>
                        <div class="detail-item"><span class="detail-label">厂商</span><span class="detail-value">${esc(device.vendor)}</span></div>
                        <div class="detail-item"><span class="detail-label">角色</span><span class="detail-value">${esc(device.role) || '-'}</span></div>
                        <div class="detail-item"><span class="detail-label">状态</span><span class="detail-value">${this.statusBadge(device.status)}</span></div>
                    </div>
                </div>
                ${healthHtml}
            `;
        } catch (error) {
            contentEl.innerHTML = `<p class="form-error">加载失败：${esc(error.message)}</p>`;
        }
    }

    /** 轮询任务状态直到完成/失败；onDone(task) 回调 */
    async pollTask(taskId, onDone, intervalMs = 1500, maxWaitMs = 120000) {
        const start = Date.now();
        const poll = async () => {
            try {
                const data = await api.getTask(taskId);
                const task = data.task;
                if (task.state === 'completed' || task.state === 'failed') {
                    onDone(task);
                    return;
                }
            } catch (error) {
                // 任务可能被清理（404）或网络抖动：超时前继续等
                if (Date.now() - start > maxWaitMs) {
                    onDone({ state: 'failed', error: error.message });
                    return;
                }
            }
            if (Date.now() - start > maxWaitMs) {
                onDone({ state: 'failed', error: '任务等待超时' });
                return;
            }
            setTimeout(poll, intervalMs);
        };
        poll();
    }

    // 拓扑操作
    async syncTopology() {
        try {
            const result = await api.syncTopology();
            if (!result.task_id) {
                alert(result.message || '同步未启动');
                return;
            }
            alert('拓扑同步已启动，完成后会自动提示');
            this.pollTask(result.task_id, (task) => {
                if (task.state === 'completed') {
                    const r = task.result || {};
                    alert(`拓扑同步完成：节点 ${r.nodes ?? '?'}，链路 ${r.edges ?? '?'}`);
                    if (this.currentPage === 'topology') this.loadPage('topology');
                } else {
                    alert(`拓扑同步失败：${task.error || '未知错误'}`);
                }
            });
        } catch (error) {
            alert(`同步失败：${error.message}`);
        }
    }

    // 流表清单：展示编译产物（Policy.flows），不是设备运行时流表
    async loadFlows(container) {
        let data;
        try {
            data = await api.getPolicies(200);
        } catch (error) {
            throw new Error(`加载流表计划失败：${error.message}`);
        }
        const policies = data.policies || [];
        this._cachedFlowPolicies = policies;

        if (!policies.length) {
            container.innerHTML = `
                <div class="card">
                    <div class="card-header">流表清单</div>
                    <div class="loading">
                        还没有编译出策略。流表计划只由 vlan_deploy 意图产生——
                        请先到「意图下发」页跑一次。
                    </div>
                </div>`;
            return;
        }

        // 按设备分组
        const groups = new Map();
        for (const p of policies) {
            const key = p.device || p.host || '未知设备';
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key).push(p);
        }

        const cards = [...groups.entries()].map(([device, items]) => `
            <div class="card">
                <div class="card-header">
                    ${esc(device)}
                    <span class="text-secondary">${items.length} 条策略</span>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>意图</th>
                            <th>编译时间</th>
                            <th>风险</th>
                            <th>流表</th>
                            <th>操作</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${items.map(p => this.renderFlowPolicyRow(p)).join('')}
                    </tbody>
                </table>
            </div>`).join('');

        container.innerHTML = `
            <p class="flows-notice">以下为编译计划（编译产物），不是设备运行时流表。</p>
            ${cards}`;
        this.bindFlowRowEvents(container);
    }

    renderFlowPolicyRow(policy) {
        const flows = policy.flows || [];
        const countCell = flows.length
            ? `<span class="badge-info">${flows.length} 条</span>`
            : '<span class="text-secondary">无流表语义</span>';
        const actions = flows.length
            ? `<button class="btn btn-sm" data-flow-toggle="${esc(policy.id)}">展开明细</button>
               <button class="btn btn-sm btn-primary" data-flow-validate="${esc(policy.id)}">校验</button>`
            : '';
        return `
            <tr>
                <td>${esc(policy.intent_title || policy.intent_key)}</td>
                <td>${esc(policy.time || '')}</td>
                <td>${this.riskBadge(policy.risk)}</td>
                <td>${countCell}</td>
                <td>${actions}</td>
            </tr>
            <tr class="flow-detail-row" data-flow-detail="${esc(policy.id)}" style="display:none;">
                <td colspan="5">${this.renderFlowDetail(flows)}</td>
            </tr>`;
    }

    renderFlowDetail(flows) {
        if (!flows.length) return '<span class="text-secondary">无流表语义</span>';
        return `
            <table class="flow-detail-table">
                <thead>
                    <tr><th>角色</th><th>VLAN</th><th>表</th><th>优先级</th><th>匹配</th><th>动作</th></tr>
                </thead>
                <tbody>
                    ${flows.map(f => `
                        <tr>
                            <td>${esc(f.role || '-')}</td>
                            <td>${esc(String(f.vlan ?? '-'))}</td>
                            <td>${esc(String(f.table ?? '-'))}</td>
                            <td>${esc(String(f.priority ?? '-'))}</td>
                            <td>${this.renderFlowMatch(f.match)}</td>
                            <td>${this.renderFlowActions(f.actions)}</td>
                        </tr>`).join('')}
                </tbody>
            </table>`;
    }

    renderFlowMatch(match) {
        const entries = Object.entries(match || {});
        if (!entries.length) return '<span class="text-secondary">-</span>';
        return entries.map(([k, v]) =>
            `<span class="flow-kv"><code>${esc(k)}</code>=<code>${esc(String(v))}</code></span>`).join(' ');
    }

    renderFlowActions(actions) {
        if (!actions || !actions.length) return '<span class="text-secondary">-</span>';
        return actions.map(a => {
            if (a.type === 'output') {
                return `<span class="flow-kv"><code>output:${esc(String(a.port ?? '?'))}</code></span>`;
            }
            return `<span class="flow-kv"><code>${esc(a.type || '?')}</code></span>`;
        }).join(' ');
    }

    bindFlowRowEvents(container) {
        container.querySelectorAll('[data-flow-toggle]').forEach(btn => {
            btn.addEventListener('click', () => {
                const row = container.querySelector(
                    `[data-flow-detail="${CSS.escape(btn.dataset.flowToggle)}"]`);
                if (!row) return;
                const shown = row.style.display !== 'none';
                row.style.display = shown ? 'none' : '';
                btn.textContent = shown ? '展开明细' : '收起';
            });
        });
        container.querySelectorAll('[data-flow-validate]').forEach(btn => {
            btn.addEventListener('click', () => this.validatePolicyFlows(btn.dataset.flowValidate, btn));
        });
    }

    async validatePolicyFlows(policyId, btn) {
        const policy = (this._cachedFlowPolicies || []).find(p => p.id === policyId);
        if (!policy || !(policy.flows || []).length) return;
        btn.disabled = true;
        const original = btn.textContent;
        btn.textContent = '校验中…';
        try {
            const result = await api.validateOpenFlow(policy.flows);
            this.showValidateResult(result, policy.flows);
        } catch (error) {
            this.showValidateResult({ ok: false, message: error.message }, policy.flows);
        } finally {
            btn.disabled = false;
            btn.textContent = original;
        }
    }

    showValidateResult(result, sourceFlows = []) {
        const overlay = document.createElement('div');
        overlay.className = 'modal-overlay';
        // compiled 与入参 flows 一一对应且同序（build_flow_mods 逐条编码），
        // 但核心 to_dict 会丢 role/vlan，故行头从原始 flows 取。
        const rows = (result.compiled || []).map((c, i) => {
            const flow = c.flow || {};
            const src = sourceFlows[i] || {};
            return `
                <div class="flow-hex-row">
                    <div class="text-secondary">${esc(src.role || flow.role || '-')} · vlan ${esc(String(src.vlan ?? flow.vlan ?? '-'))} · ${esc(String(c.bytes ?? '?'))} 字节</div>
                    <code class="flow-hex">${esc(c.hex || '')}</code>
                </div>`;
        }).join('');
        overlay.innerHTML = `
            <div class="modal-card">
                <div class="card-header">校验结果${result.ok ? '' : '（失败）'}</div>
                ${result.ok
                    ? `<p>已编译 ${esc(String(result.count))} 条 flow_mod（dry-run，未下发设备）：</p>${rows}`
                    : `<p class="form-error">${esc(result.message || '未知错误')}</p>`}
                <div class="modal-actions">
                    <button class="btn" id="flow-validate-close">关闭</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);
        overlay.querySelector('#flow-validate-close').addEventListener('click', () => overlay.remove());
        overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });
    }
}

// 全局应用实例
const app = new JalurApp();
