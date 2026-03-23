// Vue is loaded globally via script tag
const Vue = window.Vue;

import { createToolsApp, initCreateTools, createTools } from "./create_tools.js";
import userTools from "./user_tools.js";
import systemTools from "./system_tools.js";
import adminTools from "./admin_tools.js";

const appOptions = {
    ...userTools,
    data() {
        return {
            userId: '',
            authMode: 'login',
            authForm: {
                email: '',
                password: ''
            },
            authUser: '',
            authToken: '',  // JWT token for API authentication
            userToken: '',  // MCP token from user_tokens table
            authError: null,
            authInfo: '',
            activeMenu: 'system',
            debug: true,
            debugLog: [],
            loading: false,
            error: null,
            showCreateForm: false,
            expandedTools: {},
            createdTools: [],
            userToolsData: [],
            systemToolsData: [],
            expandedCategories: {},
            expandedParams: {},
            showSubscribeDialog: false,
            subscribeTool: {
                tool_name: '',
                description: '',
                user_parameters: {},
                param_description: {},
                user_param_values: {},
                tool_param_values: {}
            },
            BASE_URL: 'http://' + window.location.hostname + ':8002',
            newCustomParamName: '',
            newCustomParamValue: '',
            showToken: false,
            copySuccess: '',
            expandedGroups: {
                mcp: false,
                admin: false
            },
            currentLang: window.i18n.getStoredLang(),
            // Admin data merged from admin_tools
            ...adminTools.data()
        };
    }
};

// Explicitly merge methods
appOptions.methods = Object.assign(
    {},
    systemTools.methods || {},
    userTools.methods || {},
    createTools.methods || {},
    adminTools.methods || {},
    {
        t(key) {
            return window.i18n.t(key, this.currentLang);
        },
        switchLang(lang) {
            this.currentLang = lang;
            window.i18n.setLang(lang);
            document.title = this.t('app.title');
        },
        getAuthHeaders(extraHeaders = {}) {
            const headers = { ...extraHeaders };
            if (this.authToken) {
                headers.Authorization = `Bearer ${this.authToken}`;
            }
            return headers;
        },
        async apiFetch(url, options = {}) {
            const response = await fetch(url, {
                ...options,
                headers: this.getAuthHeaders(options.headers || {})
            });
            if (response.status === 401) {
                // Clear auth info
                localStorage.removeItem('auth_token');
                localStorage.removeItem('auth_user');
                this.authToken = '';
                this.authUser = '';
                this.userId = '';
                // Redirect to home page
                window.location.href = 'home.html';
                throw new Error(window.i18n.t('auth.msg.notLoggedIn'));
            }
            return response;
        },
        async restoreSession() {
            const token = localStorage.getItem('auth_token');
            const user = localStorage.getItem('auth_user');
            if (!token || !user) {
                // Not logged in, redirect to home page
                window.location.href = 'home.html';
                return;
            }

            this.authToken = token;
            this.authUser = user;
            this.userId = user;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/auth/me`);
                if (!response.ok) {
                    throw new Error(window.i18n.t('auth.msg.sessionExpired'));
                }
                const meData = await response.json();
                this.userRole = meData.role || 'user';
                localStorage.setItem('auth_role', this.userRole);
                // Get token from user_tokens table
                await this.getUserToken();
            } catch (error) {
                // Session expired, redirect to home page
                window.location.href = 'home.html';
            }
        },
        async handleAuthSubmit() {
            this.authError = null;
            this.authInfo = '';

            // Validate email format
            const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
            if (!this.authForm.email || !emailRegex.test(this.authForm.email)) {
                this.authError = this.t('auth.msg.invalidEmail');
                return;
            }

            if (!this.authForm.password) {
                this.authError = this.t('auth.msg.enterPassword');
                return;
            }

            if (this.authForm.password.length < 6) {
                this.authError = this.t('auth.msg.passwordMin6');
                return;
            }

            try {
                const endpoint = this.authMode === 'register' ? '/auth/register' : '/auth/login';
                const response = await fetch(`${this.BASE_URL}${endpoint}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        email: this.authForm.email,
                        password: this.authForm.password
                    })
                });

                const result = await response.json();

                if (!response.ok) {
                    // Handle error details, may be string or array
                    let errorMsg = this.t('auth.msg.authFailed');
                    if (result.detail) {
                        if (Array.isArray(result.detail)) {
                            errorMsg = result.detail.map(d => d.msg || d).join(', ');
                        } else if (typeof result.detail === 'string') {
                            errorMsg = result.detail;
                        }
                    }
                    throw new Error(errorMsg);
                }

                if (this.authMode === 'register') {
                    this.authInfo = this.t('auth.msg.registerSuccess');
                    this.authMode = 'login';
                    this.authForm.password = '';
                    return;
                }

                this.authToken = result.access_token;
                this.authUser = result.user_id;
                this.userId = result.user_id;
                this.userRole = result.role || 'user';
                localStorage.setItem('auth_token', result.access_token);
                localStorage.setItem('auth_user', result.user_id);
                localStorage.setItem('auth_role', this.userRole);
                this.authForm.password = '';
                // Get token from user_tokens table
                await this.getUserToken();
                await this.handleSystemToolsRefresh();
            } catch (error) {
                this.authError = error.message;
            }
        },
        logout(showInfo = true) {
            this.authToken = '';
            this.authUser = '';
            this.userToken = '';
            this.userRole = 'user';
            this.authForm.email = '';
            this.authForm.password = '';
            this.userId = '';
            this.showToken = false;
            this.copySuccess = '';
            localStorage.removeItem('auth_token');
            localStorage.removeItem('auth_user');
            localStorage.removeItem('auth_role');
            // Redirect to home page after logout
            window.location.href = 'home.html';
        },
        async getUserToken() {
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/auth/user-token`);
                if (response.ok) {
                    const data = await response.json();
                    this.userToken = data.token;
                }
            } catch (error) {
            }
        },
        toggleToken() {
            this.showToken = !this.showToken;
        },
        async copyToken() {
            try {
                await navigator.clipboard.writeText(this.userToken);
                this.copySuccess = this.t('auth.tokenCopied');
                setTimeout(() => {
                    this.copySuccess = '';
                }, 2000);
            } catch (err) {
                const textArea = document.createElement('textarea');
                textArea.value = this.userToken;
                textArea.style.position = 'fixed';
                textArea.style.opacity = '0';
                document.body.appendChild(textArea);
                textArea.focus();
                textArea.select();
                try {
                    document.execCommand('copy');
                    this.copySuccess = this.t('auth.tokenCopied');
                    setTimeout(() => {
                        this.copySuccess = '';
                    }, 2000);
                } catch (e) {
                    this.copySuccess = this.t('auth.copyFailed');
                }
                document.body.removeChild(textArea);
            }
        },
        toggleGroup(groupName) {
            this.expandedGroups[groupName] = !this.expandedGroups[groupName];
        },
        parseJSON(data) {
            try {
                if (!data) return {};
                if (typeof data === 'object') return data;
                const str = data.trim();
                if (str === '' || str === '{}') return {};
                return JSON.parse(str);
            } catch (e) {
                return {};
            }
        },
        addCustomParam() {
            if (this.newCustomParamName && this.newCustomParamValue) {
                this.subscribeTool.custom_params[this.newCustomParamName] = this.newCustomParamValue;
                this.newCustomParamName = '';
                this.newCustomParamValue = '';
            }
        },
        removeCustomParam(name) {
            delete this.subscribeTool.custom_params[name];
        }
    }
);

// Merge computed properties
appOptions.computed = Object.assign(
    {},
    systemTools.computed || {},
    userTools.computed || {},
    createTools.computed || {},
    adminTools.computed || {}
);

// Add mounted lifecycle hook
appOptions.mounted = function() {
    try {
        this.restoreSession();
        if (typeof this.handleSystemToolsRefresh === 'function') {
            this.handleSystemToolsRefresh();
        }
    } catch (e) {
    }
};

(Vue.default || Vue).createApp(appOptions).mount('#app');
