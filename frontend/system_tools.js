export default {
    methods: {
        async handleSystemToolsRefresh() {
            this.activeMenu = 'system';
            this.error = null;
            this.loading = true;

            try {
                const response = await this.apiFetch(`${this.BASE_URL}/system-tools`);

                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }

                const data = await response.json();
                this.systemToolsData = data;
            } catch (error) {
                this.error = window.i18n.t('system.loadFailed') + error.message;
            } finally {
                this.loading = false;
            }
        },

        toggleParams(event, toolCode) {
            event.stopPropagation();
            if (!this.expandedParams) {
                this.expandedParams = {};
            }
            const isCurrentlyExpanded = this.expandedParams[toolCode];
            const newExpandedParams = {};
            if (!isCurrentlyExpanded) {
                newExpandedParams[toolCode] = true;
            }
            this.expandedParams = newExpandedParams;
        },

        toggleCategory(categoryId) {
            if (!this.expandedCategories) {
                this.expandedCategories = {};
            }
            this.expandedCategories[categoryId] = !this.expandedCategories[categoryId];
        },


        openSubscribeDialog(tool) {
            this.subscribeTool = {
                tool_name: tool.tool_name || '',
                tool_code: tool.tool_code || '',
                description: tool.description || '',
                user_parameters: this.parseJSON(tool.user_parameters),
                param_description: this.parseJSON(tool.param_description),
                user_param_values: {},
                tool_param_values: this.parseJSON(tool.param_description),
                allow_custom_params: tool.allow_custom_params === 1,
                custom_params: {}
            };
            this.showSubscribeDialog = true;
        },

        closeSubscribeDialog() {
            this.showSubscribeDialog = false;
            this.$forceUpdate();
            this.subscribeTool = {
                tool_name: '',
                description: '',
                user_parameters: {},
                param_description: {},
                user_param_values: {},
                tool_param_values: {}
            };
            this.$forceUpdate();
        },

        async subscribeToTool() {
            if (!this.userId) {
                alert(this.t('user.msg.enterUserIdFirst'));
                return;
            }

            this.loading = true;

            try {
                const allUserParams = {
                    ...this.subscribeTool.user_param_values,
                    ...(this.subscribeTool.allow_custom_params ? this.subscribeTool.custom_params : {})
                };

                const response = await this.apiFetch(`${this.BASE_URL}/subscribe-tool`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        user_id: this.userId,
                        tool_code: this.subscribeTool.tool_code,
                        tool_name: this.subscribeTool.tool_name,
                        description: this.subscribeTool.description,
                        user_params: allUserParams,
                        tool_params: this.subscribeTool.tool_param_values
                    })
                });

                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }

                const result = await response.json();
                alert(this.t('system.subscribeSuccess'));
                this.closeSubscribeDialog();
            } catch (error) {
                alert(this.t('system.subscribeFailed') + error.message);
            } finally {
                this.loading = false;
            }
        }
    },
    computed: {
        categorizedSystemTools() {
            const categorized = {};

            if (!Array.isArray(this.systemToolsData) || this.systemToolsData.length === 0) {
                return categorized;
            }

            const toolsArray = [...this.systemToolsData];
            toolsArray.forEach(tool => {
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
