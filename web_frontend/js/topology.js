/**
 * 拓扑可视化组件（使用 Canvas API）
 */

class TopologyVisualizer {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.canvas = document.createElement('canvas');
        this.ctx = this.canvas.getContext('2d');
        this.container.appendChild(this.canvas);
        
        this.nodes = [];
        this.edges = [];
        this.scale = 1;
        this.offsetX = 0;
        this.offsetY = 0;
        
        this.setupCanvas();
        this.setupEventListeners();
    }
    
    setupCanvas() {
        const rect = this.container.getBoundingClientRect();
        this.canvas.width = rect.width;
        this.canvas.height = rect.height;
        this.canvas.style.border = '1px solid var(--border-color)';
        this.canvas.style.borderRadius = '4px';
        this.canvas.style.background = 'transparent';
    }
    
    setupEventListeners() {
        // 窗口 resize：重设 canvas 尺寸并重绘（防抖 200ms）
        this._resizeTimer = null;
        this._resizeHandler = () => {
            clearTimeout(this._resizeTimer);
            this._resizeTimer = setTimeout(() => this.handleResize(), 200);
        };
        window.addEventListener('resize', this._resizeHandler);
        
        // 鼠标滚轮缩放
        this.canvas.addEventListener('wheel', (e) => {
            e.preventDefault();
            const delta = e.deltaY > 0 ? 0.9 : 1.1;
            this.scale *= delta;
            this.scale = Math.max(0.1, Math.min(5, this.scale));
            this.draw();
        });
        
        // 鼠标拖拽平移
        let isDragging = false;
        let lastX, lastY;
        
        this.canvas.addEventListener('mousedown', (e) => {
            isDragging = true;
            lastX = e.offsetX;
            lastY = e.offsetY;
        });
        
        this.canvas.addEventListener('mousemove', (e) => {
            if (!isDragging) return;
            
            const dx = e.offsetX - lastX;
            const dy = e.offsetY - lastY;
            
            this.offsetX += dx;
            this.offsetY += dy;
            
            lastX = e.offsetX;
            lastY = e.offsetY;
            
            this.draw();
        });
        
        this.canvas.addEventListener('mouseup', () => {
            isDragging = false;
        });
        
        this.canvas.addEventListener('mouseleave', () => {
            isDragging = false;
        });
    }
    
    setData(nodes, edges) {
        this.nodes = nodes || [];
        this.edges = edges || [];
        
        // 建 id→node 映射（边查找从 O(E·N) 降到 O(E)）
        this._nodeMap = new Map();
        this.nodes.forEach(n => this._nodeMap.set(n.id, n));
        
        // 自动布局：圆形排列
        this.layoutNodes();
        
        this.draw();
    }
    
    /** 窗口 resize 时重设 canvas 尺寸并重绘 */
    handleResize() {
        const rect = this.container.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        this.canvas.width = rect.width;
        this.canvas.height = rect.height;
        this.layoutNodes();
        this.draw();
    }
    
    layoutNodes() {
        const centerX = this.canvas.width / 2;
        const centerY = this.canvas.height / 2;
        const radius = Math.min(centerX, centerY) * 0.7;
        
        this.nodes.forEach((node, index) => {
            const angle = (2 * Math.PI * index) / this.nodes.length;
            node.x = centerX + radius * Math.cos(angle);
            node.y = centerY + radius * Math.sin(angle);
        });
    }
    
    draw() {
        const ctx = this.ctx;
        const width = this.canvas.width;
        const height = this.canvas.height;
        
        // 清空画布
        ctx.clearRect(0, 0, width, height);

        // 空状态：没有节点时给一句提示，免得只剩一块空白画布
        if (!this.nodes || this.nodes.length === 0) {
            ctx.fillStyle = '#8FA0D0';
            ctx.font = '13px sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText('暂无拓扑数据 · 点击「同步拓扑」获取', width / 2, height / 2);
        }
        
        // 应用变换
        ctx.save();
        ctx.translate(this.offsetX, this.offsetY);
        ctx.scale(this.scale, this.scale);
        
        // 绘制边
        ctx.strokeStyle = 'rgba(71, 255, 255, 0.55)';
        ctx.lineWidth = 2;
        
        this.edges.forEach(edge => {
            const source = this._nodeMap ? this._nodeMap.get(edge.source) : this.nodes.find(n => n.id === edge.source);
            const target = this._nodeMap ? this._nodeMap.get(edge.target) : this.nodes.find(n => n.id === edge.target);
            
            if (source && target) {
                ctx.beginPath();
                ctx.moveTo(source.x, source.y);
                ctx.lineTo(target.x, target.y);
                ctx.stroke();
                
                // 绘制接口标签
                if (edge.interface) {
                    const midX = (source.x + target.x) / 2;
                    const midY = (source.y + target.y) / 2;
                    
                    ctx.fillStyle = '#8FA0D0';
                    ctx.font = '10px sans-serif';
                    ctx.textAlign = 'center';
                    ctx.fillText(edge.interface, midX, midY - 5);
                }
            }
        });
        
        // 绘制节点
        this.nodes.forEach(node => {
            const radius = 20;
            
            // 节点配色跟随皮肤：在线霓虹绿、离线品红、未知靛蓝
            const palette = node.status === 'online'
                ? { fill: '#082A14', stroke: '#3DFF6A' }
                : (node.status === 'offline' ? { fill: '#2E0A2E', stroke: '#FF0EF9' } : { fill: '#141A3C', stroke: '#7C9BFF' });

            // 节点背景
            ctx.fillStyle = palette.fill;
            ctx.beginPath();
            ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI);
            ctx.fill();

            // 节点边框
            ctx.strokeStyle = palette.stroke;
            ctx.lineWidth = 2;
            ctx.stroke();

            // 节点内芯：一枚小光环，圆内不写字，避免长名称撑破圆环
            ctx.strokeStyle = palette.stroke;
            ctx.lineWidth = 1.2;
            ctx.beginPath();
            ctx.arc(node.x, node.y, 6, 0, 2 * Math.PI);
            ctx.stroke();
            ctx.fillStyle = palette.stroke;
            ctx.beginPath();
            ctx.arc(node.x, node.y, 2.2, 0, 2 * Math.PI);
            ctx.fill();

            // 文字压在连线上也读得清：加一圈深色柔影
            ctx.save();
            ctx.shadowColor = 'rgba(8, 10, 26, 0.95)';
            ctx.shadowBlur = 5;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            // 节点名称（节点下方第一行）
            ctx.fillStyle = '#EAF9FF';
            ctx.font = 'bold 12px sans-serif';
            ctx.fillText(node.label || node.id, node.x, node.y + radius + 14);

            // 厂商标签（节点下方第二行）
            if (node.vendor) {
                ctx.fillStyle = '#8FA0D0';
                ctx.font = '10px sans-serif';
                ctx.fillText(node.vendor, node.x, node.y + radius + 29);
            }
            ctx.restore();
        });
        
        ctx.restore();
        
        // 绘制缩放信息
        ctx.fillStyle = '#8FA0D0';
        ctx.font = '12px sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(`缩放：${(this.scale * 100).toFixed(0)}%`, 10, height - 10);
    }
    
    reset() {
        this.scale = 1;
        this.offsetX = 0;
        this.offsetY = 0;
        this.layoutNodes();
        this.draw();
    }
    
    /** 清理：移除 resize 监听器（页面切换时调用，避免泄漏） */
    destroy() {
        if (this._resizeHandler) {
            window.removeEventListener('resize', this._resizeHandler);
            clearTimeout(this._resizeTimer);
        }
    }
}

// 导出供全局使用
window.TopologyVisualizer = TopologyVisualizer;