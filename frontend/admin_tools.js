// admin_tools.js - Admin management module
const adminTools = {
    data() {
        return {
            userRole: 'user',
            // Admin: system tool editing
            adminSystemTools: [],
            adminEditingTool: null,
            adminShowEditForm: false,
            adminNewParamDescKey: '',
            adminNewParamDescValue: '',
            adminNewParamDescRequired: true,
            adminNewUserParamKey: '',
            adminNewUserParamValue: '',
            adminTestResult: null,
            // Admin: user management
            adminUsers: [],
            adminUsersLoading: false,
        };
    },
    computed: {
        isAdmin() {
            return this.userRole === 'admin';
        },
        categorizedAdminSystemTools() {
            const categorized = {};
            (this.adminSystemTools || []).forEach(tool => {
                const category = tool.category || this.t('common.uncategorized');
                if (!categorized[category]) categorized[category] = [];
                categorized[category].push(tool);
            });
            return categorized;
        }
    },
    methods: {
        // ========= Admin: System Tool Management =========
        async handleAdminToolsRefresh() {
            this.activeMenu = 'adminTools';
            this.loading = true;
            this.error = null;
            this.adminShowEditForm = false;
            this.adminEditingTool = null;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/system-tools`);
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                this.adminSystemTools = await response.json();
            } catch (error) {
                this.error = this.t('system.loadFailed') + error.message;
            } finally {
                this.loading = false;
            }
        },

        async adminStartEditTool(tool) {
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/admin/system-tool/${tool.tool_code}`);
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                const detail = await response.json();

                const paramDesc = typeof detail.param_description === 'string'
                    ? JSON.parse(detail.param_description || '{}')
                    : (detail.param_description || {});
                const userParams = typeof detail.user_parameters === 'string'
                    ? JSON.parse(detail.user_parameters || '{}')
                    : (detail.user_parameters || {});
                const requiredParams = {};
                for (const key in paramDesc) requiredParams[key] = true;

                this.adminEditingTool = {
                    tool_name: detail.tool_name,
                    tool_code: detail.tool_code,
                    category: detail.category || '',
                    description: detail.description || '',
                    code: detail.code || '',
                    user_parameters: userParams,
                    param_description: paramDesc,
                    required_params: requiredParams,
                    allow_custom_params: detail.allow_custom_params === 1 || detail.allow_custom_params === true,
                };
                this.adminShowEditForm = true;
                this.adminTestResult = null;
            } catch (error) {
                alert(this.t('create.msg.detailFailed') + error.message);
            }
        },

        adminCancelEdit() {
            this.adminShowEditForm = false;
            this.adminEditingTool = null;
            this.adminTestResult = null;
        },

        async adminSaveTool() {
            if (!this.adminEditingTool) return;
            try {
                const payload = {
                    tool_name: this.adminEditingTool.tool_name,
                    category: this.adminEditingTool.category,
                    description: this.adminEditingTool.description,
                    code: this.adminEditingTool.code,
                    user_parameters: this.adminEditingTool.user_parameters || {},
                    param_description: this.adminEditingTool.param_description || {},
                    allow_custom_params: this.adminEditingTool.allow_custom_params ? 1 : 0,
                };
                const response = await this.apiFetch(
                    `${this.BASE_URL}/admin/system-tool/${this.adminEditingTool.tool_code}`,
                    {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload),
                    }
                );
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('create.msg.updateFailed'));
                }
                alert(this.t('create.msg.updateSuccess'));
                this.adminShowEditForm = false;
                this.adminEditingTool = null;
                await this.handleAdminToolsRefresh();
            } catch (error) {
                alert(this.t('create.msg.operationFailed') + error.message);
            }
        },

        async adminDeleteTool(toolCode) {
            if (!confirm(this.t('admin.msg.confirmDelete'))) return;
            try {
                const response = await this.apiFetch(
                    `${this.BASE_URL}/admin/system-tool/${toolCode}`,
                    { method: 'DELETE' }
                );
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('admin.msg.deleteFailed'));
                }
                alert(this.t('admin.msg.deleteSuccess'));
                await this.handleAdminToolsRefresh();
            } catch (error) {
                alert(this.t('admin.msg.deleteFailed') + ': ' + error.message);
            }
        },

        // Admin tool param helpers (reuse pattern from create_tools)
        adminAddParamDesc() {
            const name = (this.adminNewParamDescKey || '').trim();
            if (!name || !this.adminEditingTool) return;
            if (!this.adminEditingTool.param_description) this.adminEditingTool.param_description = {};
            if (!this.adminEditingTool.required_params) this.adminEditingTool.required_params = {};
            this.adminEditingTool.param_description[name] = (this.adminNewParamDescValue || '').trim();
            this.adminEditingTool.required_params[name] = this.adminNewParamDescRequired;
            this.adminNewParamDescKey = '';
            this.adminNewParamDescValue = '';
            this.adminNewParamDescRequired = true;
            this.adminGenerateCode();
            this.$forceUpdate();
        },

        adminRemoveParamDesc(param) {
            if (!this.adminEditingTool) return;
            if (this.adminEditingTool.param_description && param in this.adminEditingTool.param_description) {
                delete this.adminEditingTool.param_description[param];
            }
            if (this.adminEditingTool.required_params && param in this.adminEditingTool.required_params) {
                delete this.adminEditingTool.required_params[param];
            }
            this.adminGenerateCode();
            this.$forceUpdate();
        },

        adminToggleParamRequired(param, event) {
            if (!this.adminEditingTool) return;
            if (!this.adminEditingTool.required_params) this.adminEditingTool.required_params = {};
            this.adminEditingTool.required_params[param] = event.target.checked;
            this.adminGenerateCode();
            this.$forceUpdate();
        },

        adminAddUserParam() {
            const name = (this.adminNewUserParamKey || '').trim();
            if (!name || !this.adminEditingTool) return;
            if (!this.adminEditingTool.user_parameters) this.adminEditingTool.user_parameters = {};
            this.adminEditingTool.user_parameters[name] = (this.adminNewUserParamValue || '').trim();
            this.adminNewUserParamKey = '';
            this.adminNewUserParamValue = '';
            this.adminGenerateCode();
            this.$forceUpdate();
        },

        adminRemoveUserParam(param) {
            if (!this.adminEditingTool) return;
            if (this.adminEditingTool.user_parameters && param in this.adminEditingTool.user_parameters) {
                delete this.adminEditingTool.user_parameters[param];
            }
            this.adminGenerateCode();
            this.$forceUpdate();
        },

        adminGenerateCode() {
            if (!this.adminEditingTool) return;
            const toolName = (this.adminEditingTool.tool_name || 'my_tool').replace(/[^a-zA-Z0-9_]/g, '_').toLowerCase();
            const params = this.adminEditingTool.param_description || {};
            const required = this.adminEditingTool.required_params || {};
            const userParams = this.adminEditingTool.user_parameters || {};

            let lines = ['from pydantic import Field', ''];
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
            this.adminEditingTool.code = lines.join('\n');
        },

        async adminTestCode() {
            if (!this.adminEditingTool || !this.adminEditingTool.code) {
                this.adminTestResult = { success: false, message: this.t('create.msg.writeCodeFirst') };
                this.$forceUpdate();
                return;
            }
            this.adminTestResult = null;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/test-tool-code`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        code: this.adminEditingTool.code,
                        user_parameters: this.adminEditingTool.user_parameters || {},
                        param_description: this.adminEditingTool.param_description || {},
                    }),
                });
                this.adminTestResult = await response.json();
            } catch (error) {
                this.adminTestResult = { success: false, message: this.t('create.msg.requestFailed') + error.message };
            }
            this.$forceUpdate();
        },

        // ========= Admin: User Management =========
        async handleAdminUsersRefresh() {
            this.activeMenu = 'adminUsers';
            this.adminUsersLoading = true;
            this.error = null;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/admin/users`);
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                this.adminUsers = await response.json();
            } catch (error) {
                this.error = this.t('admin.msg.loadUsersFailed') + error.message;
            } finally {
                this.adminUsersLoading = false;
            }
        },

        async adminDeleteUser(userId) {
            if (!confirm(this.t('admin.msg.confirmDeleteUser'))) return;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/admin/users/${userId}`, {
                    method: 'DELETE',
                });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('admin.msg.deleteUserFailed'));
                }
                this.adminUsers = this.adminUsers.filter(u => u.user_id !== userId);
            } catch (error) {
                alert(this.t('admin.msg.deleteUserFailed') + ': ' + error.message);
            }
        },

        async adminResetPassword(userId) {
            if (!confirm(this.t('admin.msg.confirmResetPassword'))) return;
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/admin/users/${userId}/reset-password`, {
                    method: 'PUT',
                });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('admin.msg.resetPasswordFailed'));
                }
                alert(this.t('admin.msg.resetPasswordSuccess'));
            } catch (error) {
                alert(this.t('admin.msg.resetPasswordFailed') + ': ' + error.message);
            }
        },

        async adminUpdateUserRole(userId, newRole) {
            try {
                const response = await this.apiFetch(`${this.BASE_URL}/admin/users/${userId}/role`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ role: newRole }),
                });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || this.t('admin.msg.updateRoleFailed'));
                }
                // Update local data
                const user = this.adminUsers.find(u => u.user_id === userId);
                if (user) user.role = newRole;
            } catch (error) {
                alert(this.t('admin.msg.updateRoleFailed') + ': ' + error.message);
                // Reload to reset
                await this.handleAdminUsersRefresh();
            }
        },
    }
};

export default adminTools;
