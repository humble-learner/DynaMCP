export default {
    data() {
        return {
            editingToolId: null,
            editingToolCode: null,
            editingTool: {},
        };
    },

    methods: {
        async handleUserToolsRefresh() {
            this.activeMenu = 'user';
            this.error = null;
            this.editingTool = {
                tool_name: '',
                func_desctiption: '',
                func_param: {},
                config: {},
                newConfigKey: '',
                newConfigValue: ''
            };
            if (!this.userId) {
                this.error = this.t('user.msg.enterUserId');
                return;
            }

            this.loading = true;

            try {
                const response = await this.apiFetch(`${this.BASE_URL}/user-tools/${this.userId}`);
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                this.userToolsData = await response.json();
                this.loading = false;
            } catch (error) {
                this.error = this.t('user.msg.loadFailed') + error.message;
                this.loading = false;
            }
        },

        async toggleToolStatus(toolName, isEnabled) {
            if (!this.userId) {
                alert(this.t('user.msg.enterUserIdFirst'));
                return;
            }

            const tool = this.userToolsData.find(t => t.tool_name === toolName);
            if (!tool) {
                alert(this.t('user.msg.toolNotFound'));
                return;
            }

            try {
                const response = await this.apiFetch(`${this.BASE_URL}/user-tools/${this.userId}/${tool.id}`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        tool_name: toolName,
                        func_desctiption: tool.func_desctiption,
                        func_param: tool.func_param,
                        config: tool.config,
                        is_active: isEnabled
                    })
                });

                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }

                const result = await response.json();
                tool.is_enabled = isEnabled;

            } catch (error) {
                alert(this.t('user.msg.statusUpdateFailed') + error.message);
                this.handleUserToolsRefresh();
            }
        },

        editTool(toolId) {
            const tool = this.userToolsData.find(t => t.id === parseInt(toolId));
            if (!tool) {
                alert(this.t('user.msg.toolNotFound'));
                return;
            }

            this.editingToolId = toolId;
            this.editingTool = {
                tool_name: tool.tool_name || '',
                func_desctiption: tool.func_desctiption || '',
                func_param: this.parseJSON(tool.func_param),
                config: this.parseJSON(tool.config),
                allow_custom_params: tool.allow_custom_params === 1,
                protected_fields: tool.protected_fields ? this.parseJSON(tool.protected_fields) : [],
                newConfigKey: '',
                newConfigValue: ''
            };
            this.$forceUpdate();
        },
        async cancelUsertoolEdit(){
            this.editingToolId = null;
            this.$forceUpdate();
        },

        addConfig() {
            const key = (this.editingTool.newConfigKey || '').trim();
            const value = (this.editingTool.newConfigValue || '').trim();
            if (!key) {
                alert(this.t('user.msg.enterConfigName'));
                return;
            }
            if (!this.editingTool.config) {
                this.editingTool.config = {};
            }
            this.editingTool.config[key] = value;
            this.editingTool.newConfigKey = '';
            this.editingTool.newConfigValue = '';
            this.$forceUpdate();
        },

        removeConfig(key) {
            if (this.editingTool.config && key in this.editingTool.config) {
                delete this.editingTool.config[key];
                this.$forceUpdate();
            }
        },

        async saveTool(toolId) {
            if (!this.userId) {
                alert(this.t('user.msg.enterUserIdFirst'));
                return;
            }

            const tool = this.userToolsData.find(t => t.id === parseInt(toolId));
            if (!tool) {
                alert(this.t('user.msg.toolNotFound'));
                return;
            }

            try {
                const response = await this.apiFetch(`${this.BASE_URL}/user-tools/${this.userId}/${toolId}`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        instance_name: this.editingTool.tool_name,
                        instance_description: this.editingTool.func_desctiption,
                        instance_config: this.editingTool.config,
                        param_description: this.editingTool.func_param,
                        is_active: tool.is_enabled
                    })
                });

                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }

                const result = await response.json();

                tool.tool_name = this.editingTool.tool_name;
                tool.func_desctiption = this.editingTool.func_desctiption;
                tool.func_param = JSON.stringify(this.editingTool.func_param);
                tool.config = JSON.stringify(this.editingTool.config);
                this.cancelUsertoolEdit();
            } catch (error) {
                alert(this.t('user.msg.updateFailed') + error.message);
            }
        }
    },
    computed: {
        categorizedUserTools() {
            const categorized = {};
            this.userToolsData.forEach(tool => {
                const category = tool.category || window.i18n.t('common.uncategorized');
                if (!categorized[category]) {
                    categorized[category] = [];
                }
                categorized[category].push(tool);
            });
            return categorized;
        }
    }
}
