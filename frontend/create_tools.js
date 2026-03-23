// Create tool Vue app
const { createApp } = Vue;


export const createTools = {
    data() {
        return {
            showCreateDialog: false,
            newTool: {
                tool_name: '',
                tool_code: '',
                description: '',
                code: '',
                user_parameters: []
            },
            selectedTool: null,
            md: null,
            currentTool: null,
            showCreateForm: false,
            isEditCreatedTool: false,
            newParamDescKey: '',
            newParamDescValue: '',
            newParamDescRequired: true,
            newUserParamKey: '',
            newUserParamValue: '',
            shareToolCode: '',
            shareTargetEmails: '',
            testResult: null
        };
    },
    methods: {
        initCurrentTool() {
            this.currentTool = {
                tool_name: '',
                description: '',
                code: '',
                user_parameters: {},
                param_description: {},
                required_params: {},
                allow_custom_params: true
            };
        },
        toggleCreateForm() {
            this.showCreateForm = !this.showCreateForm;
            if (this.showCreateForm) {
                this.isEditCreatedTool = false;
                this.initCurrentTool();
            }
        },
        async handleCreateToolsRefresh() {
            this.activeMenu = 'create';
            this.error = null;
            this.loading = true;
            this.$forceUpdate();
            this.expandedTools = {};
            this.isEditCreatedTool = false;
            this.showCreateForm = false;

            if (!this.userId) {
                this.error = this.t('user.msg.enterUserId');
                this.loading = false;
                return;
            }

            try {
                const response = await this.apiFetch(`${this.BASE_URL}/user-created-tools/${this.userId}`);
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                this.createdTools = await response.json();
                this.loading = false;
            } catch (error) {
                this.error = this.t('create.msg.listFailed') + error.message;
                this.loading = false;
            }

            setTimeout(() => {
                const container = document.getElementById('create-tools-container');
                if (container && !initCreateTools()) {
                }
            }, 100);
        },

        async getToolDetail(toolCode) {
            if (!this.userId || !toolCode) {
                this.error = this.t('create.msg.idAndCodeRequired');
                return;
            }

            try {

                const response = await this.apiFetch(`${this.BASE_URL}/user-created-tool/${this.userId}/${toolCode}`);
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                this.selectedTool = await response.json();

                return this.selectedTool;
            } catch (error) {
                this.error = this.t('create.msg.detailFailed') + error.message;
                this.loading = false;
                return null;
            }
        },
        getMarkdownCode(code) {
            if (!code) return '';

            // Wrap code in a Markdown code block
            const cleanCode = code.trim();
            return `\`\`\`python\n${cleanCode}\n\`\`\``;
        },

        getRenderedMarkdown(code) {
            const markdownCode = this.getMarkdownCode(code);
            if (!markdownCode) return '';

            if (!this.md) {
                this.md = window.markdownit();
            }
            return this.md.render(markdownCode);
        },

        showCreateToolDialog() {
            this.showCreateDialog = true;
        },

        addParameter() {
            this.newTool.user_parameters.push({
                name: '',
                description: ''
            });
        },

        removeParameter(index) {
            this.newTool.user_parameters.splice(index, 1);
        },

        async toggleToolExpansion(toolCode) {
            const isCurrentlyExpanded = this.expandedTools[toolCode];

            // Collapse all tools
            for (let key in this.expandedTools) {
                this.expandedTools[key] = false;
            }

            // Expand current tool if it was collapsed
            if (!isCurrentlyExpanded) {
                this.expandedTools[toolCode] = true;
            }

            // Load details only when expanding
            if (this.expandedTools[toolCode]) {
                try {
                    const tool = await this.getToolDetail(toolCode);
                    if (tool) {
                        this.selectedTool = tool;
                    }
                } catch (error) {
                }
            }

            // Force view update
            this.$forceUpdate();
        },

        async submitTool() {
            if (!this.currentTool || !this.currentTool.tool_name) {
                alert(this.t('create.msg.enterToolName'));
                return;
            }
            try {
                let url, method;
                const payload = {
                    tool_name: this.currentTool.tool_name,
                    description: this.currentTool.description,
                    code: this.currentTool.code,
                    user_parameters: this.currentTool.user_parameters || {},
                    param_description: this.currentTool.param_description || {},
                    allow_custom_params: this.currentTool.allow_custom_params ? 1 : 0,
                    owner: this.userId,
                };

                if (this.isEditCreatedTool && this.currentTool.tool_code) {
                    url = `${this.BASE_URL}/update-created-tool/${this.currentTool.tool_code}`;
                    method = 'PUT';
                } else {
                    url = `${this.BASE_URL}/create-tool`;
                    method = 'POST';
                    payload.tool_type = 'user';
                    payload.category = 'custom';
                    payload.is_active = true;
                    payload.is_public = false;
                }

                const response = await this.apiFetch(url, {
                    method,
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });

                if (!response.ok) {
                    const errData = await response.json().catch(() => ({}));
                    throw new Error(errData.detail || (this.isEditCreatedTool ? this.t('create.msg.updateFailed') : this.t('create.msg.createFailed')));
                }

                const isEdit = this.isEditCreatedTool;
                await this.handleCreateToolsRefresh();
                alert(isEdit ? this.t('create.msg.updateSuccess') : this.t('create.msg.createSuccess'));
            } catch (error) {
                alert(this.t('create.msg.operationFailed') + error.message);
            }
        },

        startEditTool(tool) {
            const paramDesc = typeof tool.param_description === 'string'
                ? JSON.parse(tool.param_description || '{}')
                : (tool.param_description || {});
            const requiredParams = {};
            for (const key in paramDesc) {
                requiredParams[key] = true;
            }
            const userParams = typeof tool.user_parameters === 'string'
                ? JSON.parse(tool.user_parameters || '{}')
                : (tool.user_parameters || {});
            this.currentTool = {
                tool_name: tool.tool_name,
                tool_code: tool.tool_code,
                description: tool.description,
                code: tool.code,
                user_parameters: userParams,
                param_description: paramDesc,
                required_params: requiredParams,
                allow_custom_params: tool.allow_custom_params === 1 || tool.allow_custom_params === true
            };
            this.showCreateForm = true;
            this.isEditCreatedTool = true;
        },

        cancelEdit() {
            this.showCreateForm = false;
            this.isEditCreatedTool = false;
        },

        showShareInput(toolCode) {
            this.shareToolCode = toolCode;
            this.shareTargetEmails = '';
            this.$forceUpdate();
        },

        cancelShare() {
            this.shareToolCode = '';
            this.shareTargetEmails = '';
            this.$forceUpdate();
        },

        async shareTool(toolCode) {
            const input = (this.shareTargetEmails || '').trim();
            if (!input) {
                alert(this.t('create.msg.enterTargetEmail'));
                return;
            }
            const emails = input.split(/[,，\s]+/).filter(e => e);
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/share-tool`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ tool_code: toolCode, emails: emails })
                });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('create.msg.shareFailed'));
                }
                const result = await response.json();
                alert(result.message || this.t('create.msg.shareSuccess'));
                this.shareToolCode = '';
                this.shareTargetEmails = '';
            } catch (error) {
                alert(this.t('create.msg.shareFailed') + ': ' + error.message);
            }
        },

        async promoteTool(toolCode) {
            if (!confirm(this.t('create.msg.confirmPromote'))) return;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/promote-tool/${toolCode}`, {
                    method: 'PUT'
                });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('create.msg.promoteFailed'));
                }
                alert(this.t('create.msg.promoteSuccess'));
                await this.handleCreateToolsRefresh();
            } catch (error) {
                alert(this.t('create.msg.promoteFailed') + ': ' + error.message);
            }
        },

        addParamDesc() {
            const name = (this.newParamDescKey || '').trim();
            if (!name) return;
            if (!this.currentTool.param_description) {
                this.currentTool.param_description = {};
            }
            if (!this.currentTool.required_params) {
                this.currentTool.required_params = {};
            }
            this.currentTool.param_description[name] = (this.newParamDescValue || '').trim();
            this.currentTool.required_params[name] = this.newParamDescRequired;
            this.newParamDescKey = '';
            this.newParamDescValue = '';
            this.newParamDescRequired = true;
            this.generateCode();
            this.$forceUpdate();
        },

        removeParamDesc(param) {
            if (this.currentTool.param_description && param in this.currentTool.param_description) {
                delete this.currentTool.param_description[param];
            }
            if (this.currentTool.required_params && param in this.currentTool.required_params) {
                delete this.currentTool.required_params[param];
            }
            this.generateCode();
            this.$forceUpdate();
        },

        toggleParamRequired(param, event) {
            if (!this.currentTool.required_params) {
                this.currentTool.required_params = {};
            }
            this.currentTool.required_params[param] = event.target.checked;
            this.generateCode();
            this.$forceUpdate();
        },

        addUserParam() {
            const name = (this.newUserParamKey || '').trim();
            if (!name) return;
            if (!this.currentTool.user_parameters) {
                this.currentTool.user_parameters = {};
            }
            this.currentTool.user_parameters[name] = (this.newUserParamValue || '').trim();
            this.newUserParamKey = '';
            this.newUserParamValue = '';
            this.generateCode();
            this.$forceUpdate();
        },

        removeUserParam(param) {
            if (this.currentTool.user_parameters && param in this.currentTool.user_parameters) {
                delete this.currentTool.user_parameters[param];
            }
            this.generateCode();
            this.$forceUpdate();
        },

        async testCode() {
            if (!this.currentTool || !this.currentTool.code) {
                this.testResult = { success: false, message: this.t('create.msg.writeCodeFirst') };
                this.$forceUpdate();
                return;
            }
            this.testResult = null;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/test-tool-code`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        code: this.currentTool.code,
                        user_parameters: this.currentTool.user_parameters || {},
                        param_description: this.currentTool.param_description || {}
                    })
                });
                const result = await response.json();
                this.testResult = result;
            } catch (error) {
                this.testResult = { success: false, message: this.t('create.msg.requestFailed') + error.message };
            }
            this.$forceUpdate();
        },

        generateCode() {
            if (!this.currentTool) return;
            const toolName = (this.currentTool.tool_name || 'my_tool').replace(/[^a-zA-Z0-9_]/g, '_').toLowerCase();
            const params = this.currentTool.param_description || {};
            const required = this.currentTool.required_params || {};
            const userParams = this.currentTool.user_parameters || {};

            let lines = ['from pydantic import Field', ''];
            
            // Function signature
            const paramKeys = Object.keys(params);
            if (paramKeys.length > 0) {
                lines.push(`async def ${toolName}(`);
                paramKeys.forEach((key, idx) => {
                    const isRequired = required[key] !== false;
                    const defaultVal = isRequired ? '...' : 'None';
                    const typeSuffix = isRequired ? 'str' : 'str | None';
                    const comma = idx < paramKeys.length - 1 ? ',' : '';
                    lines.push(`    ${key}: ${typeSuffix} = Field(`);
                    lines.push(`        ${defaultVal},`);
                    lines.push(`        description=parameters.get('${key}')`);
                    lines.push(`    )${comma}`);
                });
                lines.push('):');
            } else {
                lines.push(`async def ${toolName}():`);
            }

            // Function body - user params via config.get
            const userParamKeys = Object.keys(userParams);
            if (userParamKeys.length > 0) {
                lines.push('');
                userParamKeys.forEach(key => {
                    lines.push(`    ${key} = config.get('${key}', '')`);
                });
            }

            lines.push('');
            lines.push('    result = None');
            lines.push('');
            lines.push('    return result');

            this.currentTool.code = lines.join('\n');
        }
    }
};

export function createToolsApp() {
  const app = createApp({
    setup() {
        // Preserve original setup logic
        const userId = ref('');
        const activeMenu = ref('');
        const createdTools = ref([]);
        const loading = ref(false);
        const error = ref(null);
        
        return {
            userId,
            activeMenu,
            createdTools,
            loading,
            error
        };
    }
  });

  return app;
}

// Initialize create tool form
function initCreateTools() {
    const form = document.getElementById('create-tool-form');
    if (!form) {
        return false;
    }

    const paramsContainer = document.getElementById('params-container');
    const resultDiv = document.getElementById('result');

    // Add parameter button event
    document.getElementById('add-param').addEventListener('click', () => {
        const paramDiv = document.createElement('div');
        paramDiv.className = 'param-group';
        paramDiv.innerHTML = `
            <input type="text" placeholder="${window.i18n.t('common.paramName')}" class="param-name">
            <input type="text" placeholder="${window.i18n.t('common.paramDesc')}" class="param-desc">
            <button type="button" class="remove-param">${window.i18n.t('common.delete')}</button>
        `;
        paramsContainer.appendChild(paramDiv);
    });

    // Form submit event
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const toolName = document.getElementById('tool-name').value;
        const toolDesc = document.getElementById('tool-desc').value;
        const pythonCode = document.getElementById('python-code').value;
        const owner = document.getElementById('userId').value; // Get userId from DOM
        const params = {};
        document.querySelectorAll('.param-group').forEach(group => {
            const name = group.querySelector('.param-name').value;
            const desc = group.querySelector('.param-desc').value;
            if (name) {
                params.push({ name, description: desc, type: "string" });
            }
        });

        try {
            const token = localStorage.getItem('auth_token');
            const response = await fetch(`http://${window.location.hostname}:8002/create-tool`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    ...(token ? { Authorization: `Bearer ${token}` } : {})
                },
                body: JSON.stringify({
                    tool_name: toolName,
                    description: toolDesc,
                    code: pythonCode,
                    user_parameters: params,
                    tool_type: 'user',
                    owner: owner,
                    category: 'custom',
                    allow_custom_params: true,
                    is_active: true,
                    is_public: false
                })
            });

            if (!response.ok) {
                throw new Error(window.i18n.t('create.msg.createFailed'));
            }

            resultDiv.innerHTML = `<div class="success">${window.i18n.t('create.msg.createSuccess')}</div>`;
            form.reset();
            paramsContainer.innerHTML = '';
        } catch (error) {
            resultDiv.innerHTML = `<div class="error">${window.i18n.t('create.msg.createFailed')}: ${error.message}</div>`;
        }
    });

    return true;
}

export { initCreateTools };
