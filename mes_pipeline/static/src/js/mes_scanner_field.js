/** @odoo-module **/
/**
 * 扫码台扫码框：扫码枪自动适配（Odoo 20 / Owl 3 写法）
 *
 * 适配逻辑（不依赖具体枪型号）：
 * 1. 焦点常驻：打开扫码台、提交完一码后，焦点自动回到扫码框，操作工不用点鼠标；
 * 2. 扫完即过站：扫到回车/制表符直接提交；没有回车的枪靠「停止输入 N 毫秒」判定整码结束；
 * 3. 手动输入不误触：静默判定时间可在「扫码枪配置」里调大，手输时不会半截就提交；
 * 4. 反馈明确：成功一声短鸣 + 绿框，拦截两声低鸣 + 红框，提示文字留在框下；
 * 5. 连扫不断档：走 api_scan 只更新字段，不重开弹窗，界面不闪、焦点不丢。
 *
 * Owl 3 注意：
 * - 组件属性用 useProps({...}) 定义，不能写 static props；
 * - DOM 引用用 signal.ref()，模板里写 t-ref="this.input"，读取时 this.input()；
 * - 本地响应式状态用 proxy({...})，没有 useState / useRef。
 */
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Component, onMounted, onWillUnmount, proxy, signal, t, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export class MesScannerField extends Component {
    static template = "mes_pipeline.MesScannerField";

    props = useProps({
        ...standardFieldProps,
        placeholder: t.string().optional(""),
    });

    input = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ busy: false, flash: "", hint: "" });
        this.settleTimer = null;
        this.flashTimer = null;
        this.audioCtx = null;
        onMounted(() => {
            // 弹窗渲染完成后再抢焦点，避免被 dialog 的 autofocus 逻辑覆盖
            setTimeout(() => this.focusInput(), 120);
        });
        onWillUnmount(() => {
            clearTimeout(this.settleTimer);
            clearTimeout(this.flashTimer);
        });
    }

    // ------------------------------------------------------------------
    // 取自「扫码枪配置」的运行时参数
    // ------------------------------------------------------------------
    get data() {
        return this.props.record.data;
    }

    get settleMs() {
        const value = this.data.scanner_settle_ms;
        return typeof value === "number" ? Math.max(value, 40) : 150;
    }

    get autoSubmit() {
        return this.data.scanner_auto_submit !== false;
    }

    get soundOn() {
        return this.data.scanner_sound !== false;
    }

    get value() {
        return this.data[this.props.name] || "";
    }

    get placeholder() {
        return this.props.placeholder || "扫描产品二维码 / 订单号，扫完自动过站";
    }

    // ------------------------------------------------------------------
    // 焦点
    // ------------------------------------------------------------------
    focusInput() {
        const el = this.input();
        if (el && !this.state.busy) {
            el.focus();
            el.select();
        }
    }

    // ------------------------------------------------------------------
    // 输入与提交
    // ------------------------------------------------------------------
    onInput(ev) {
        const value = ev.target.value;
        this.props.record.update({ [this.props.name]: value });
        clearTimeout(this.settleTimer);
        if (!this.autoSubmit || !value) {
            return;
        }
        this.settleTimer = setTimeout(() => this.submit(value), this.settleMs);
    }

    async onKeydown(ev) {
        if (ev.key !== "Enter" && ev.key !== "Tab") {
            return;
        }
        const value = (ev.target.value || "").trim();
        // 回车一定是收尾符；制表符只有在框里已有内容时才当收尾，
        // 否则保留 Tab 的默认跳转，方便键盘用户切到数量/备注。
        if (ev.key === "Tab" && value.length < 3) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        clearTimeout(this.settleTimer);
        await this.submit(value);
    }

    async submit(raw) {
        const code = (raw || "").trim();
        if (!code || this.state.busy) {
            return;
        }
        this.state.busy = true;
        const data = this.data;
        try {
            const res = await this.orm.call("mes.scan.wizard", "api_scan", [], {
                barcode: code,
                workstation_id: data.workstation_id ? data.workstation_id.id : false,
                process_id: data.process_id ? data.process_id.id : false,
                qty_ok: data.qty_ok === undefined ? 1.0 : data.qty_ok,
                qty_ng: data.qty_ng || 0.0,
                remark: data.remark || false,
                ack_now: !!data.ack_now,
                auto_process: data.auto_process,
            });
            await this.applyResult(res);
        } catch (error) {
            this.state.hint = "提交失败：" + (error.message || error);
            this.flash("error");
            this.beep("error");
        } finally {
            this.state.busy = false;
            setTimeout(() => this.focusInput(), 30);
        }
    }

    async applyResult(res) {
        // 逐个字段写回：只读字段、日期格式等任何一个写不进去时，
        // 不影响其它字段（尤其是扫码框清空），界面不会因此"卡住"。
        const applyOne = async (key, value) => {
            try {
                await this.props.record.update({ [key]: value });
            } catch (error) {
                // 写不进去就跳过，提示信息仍由本组件显示
            }
        };
        await applyOne(this.props.name, "");
        const rest = {
            result_level: res.level,
            result_message: res.message,
            today_ok: res.today_ok,
            today_blocked: res.today_blocked,
            last_barcode: res.last_barcode || false,
        };
        if (res.order_id) {
            rest.order_id = { id: res.order_id, display_name: res.order_name };
        }
        if (res.process_id) {
            rest.process_id = { id: res.process_id, display_name: res.process_name };
        }
        for (const key of Object.keys(rest)) {
            await applyOne(key, rest[key]);
        }
        // 上方横幅能显示完整原因时，框下只留一句状态，避免同一句话出现两遍；
        // 横幅写不进去（只读/权限受限）时，退回到把完整提示显示在框下。
        const bannerShown = this.data.result_message === res.message;
        if (bannerShown) {
            this.state.hint = res.level === "blocked" ? "✖ 已拦截，原因见上方提示" : "✔ 已过站，可继续扫下一件";
        } else {
            this.state.hint = res.message;
        }
        this.flash(res.level === "blocked" ? "error" : "ok");
        this.beep(res.level === "blocked" ? "error" : "ok");
        const el = this.input();
        if (el) {
            el.value = "";
            el.select();
        }
    }

    // ------------------------------------------------------------------
    // 视觉 / 声音反馈
    // ------------------------------------------------------------------
    flash(kind) {
        this.state.flash = kind;
        clearTimeout(this.flashTimer);
        this.flashTimer = setTimeout(() => {
            this.state.flash = "";
        }, 1000);
    }

    beep(kind) {
        if (!this.soundOn) {
            return;
        }
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) {
                return;
            }
            this.audioCtx = this.audioCtx || new Ctx();
            const ctx = this.audioCtx;
            if (ctx.state === "suspended") {
                ctx.resume();
            }
            const play = (freq, offset, duration) => {
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.type = "sine";
                osc.frequency.value = freq;
                gain.gain.value = 0.12;
                osc.connect(gain);
                gain.connect(ctx.destination);
                osc.start(ctx.currentTime + offset);
                osc.stop(ctx.currentTime + offset + duration);
            };
            if (kind === "ok") {
                play(1046, 0, 0.08);
            } else {
                play(330, 0, 0.11);
                play(220, 0.13, 0.15);
            }
        } catch (error) {
            // 浏览器要求先有用户交互才允许出声，这里静默失败即可
        }
    }
}

export const mesScannerField = {
    component: MesScannerField,
    displayName: "扫码枪输入",
    supportedTypes: ["char"],
    extractProps: ({ attrs }) => ({
        placeholder: attrs.placeholder,
    }),
};

registry.category("fields").add("mes_scanner", mesScannerField);