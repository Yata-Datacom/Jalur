/**
 * 可切换主题：默认不启用（body 上没有 data-theme）。
 *
 *   地址栏：?theme=layers / slicer / cyanotype / etching / pointcloud /
 *           chiaroscuro / papercraft / constructivist /
 *           sacredheart-etching / sacredheart-pointcloud / sacredheart-voxel；?theme= 复位
 *   控制台：JalurThemes.set('layers') / JalurThemes.set('') / JalurThemes.list
 *
 * 选择记在 localStorage 的 jalur.theme 里；地址栏参数优先于已记的选择。
 * 主题只改场景图与面板语言，状态色语义不变。
 */
(function () {
    'use strict';

    var THEMES = ['layers', 'slicer', 'cyanotype', 'etching', 'pointcloud',
                 'chiaroscuro', 'papercraft', 'constructivist',
                 'sacredheart-etching', 'sacredheart-pointcloud', 'sacredheart-voxel'];
    var KEY = 'jalur.theme';

    function isKnown(name) {
        return THEMES.indexOf(name) !== -1;
    }

    function apply(name) {
        if (name) {
            document.body.setAttribute('data-theme', name);
        } else {
            document.body.removeAttribute('data-theme');
        }
    }

    function readStored() {
        try {
            return window.localStorage.getItem(KEY);
        } catch (e) {
            return null;
        }
    }

    function set(name) {
        name = name || '';
        if (name && !isKnown(name)) {
            return false;
        }
        apply(name);
        try {
            if (name) {
                window.localStorage.setItem(KEY, name);
            } else {
                window.localStorage.removeItem(KEY);
            }
        } catch (e) {
            /* 隐私模式下写不进去：本次会话内仍然生效 */
        }
        return true;
    }

    var params = new URLSearchParams(window.location.search);
    var initial = '';
    if (params.has('theme')) {
        var fromUrl = params.get('theme') || '';
        initial = isKnown(fromUrl) ? fromUrl : '';
        set(initial);
    } else {
        var stored = readStored();
        initial = isKnown(stored) ? stored : '';
        apply(initial);
    }

    window.JalurThemes = {
        list: THEMES.slice(),
        current: function () {
            return document.body.getAttribute('data-theme') || '';
        },
        set: set
    };
})();
