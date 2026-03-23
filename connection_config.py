"""Configuration management module.

Provides loading, access, and reload of YAML config files.
Supports dot-separated nested config access.
"""

import yaml
from pathlib import Path
from typing import Any, Optional, Dict
import logging

logger = logging.getLogger(__name__)


class ConfigManager:
    """Configuration manager (singleton pattern).

    Loads and manages YAML config files with convenient access.
    Configs at the same path are loaded once and reused.

    Attributes:
        config_path: Path to the config file
        config_data: Loaded config data dictionary
        _file_mtime: Last modification time of the config file for change detection
    """
    
    _instances: Dict[str, 'ConfigManager'] = {}
    
    def __new__(cls, config_path: Optional[str] = None) -> 'ConfigManager':
        resolved = str(Path(config_path).resolve()) if config_path else str(cls._get_default_config_path().resolve())
        if resolved in cls._instances:
            return cls._instances[resolved]
        instance = super().__new__(cls)
        instance._initialized = False
        cls._instances[resolved] = instance
        return instance
    
    def __init__(self, config_path: Optional[str] = None) -> None:
        """Initialize the config manager.

        Args:
            config_path: Config file path, defaults to config.yaml in the current directory
        """
        if self._initialized:
            return
        self._initialized = True
        self.config_path = Path(config_path) if config_path else self._get_default_config_path()
        self.config_data: Dict[str, Any] = {}
        self._file_mtime: Optional[float] = None
        self._load_config()
    
    @staticmethod
    def _get_default_config_path() -> Path:
        """Get default config file path.

        Returns:
            Path object for the default config file
        """
        return Path(__file__).parent / "config.yaml"
    
    def _load_config(self) -> None:
        """Load YAML config file.

        Returns an empty dict and logs if the file is missing or parsing fails.
        """
        if not self.config_path.exists():
            logger.warning(f"Config file {self.config_path} not found")
            self.config_data = {}
            return
        
        try:
            with open(self.config_path, 'r', encoding='utf-8') as file:
                self.config_data = yaml.safe_load(file) or {}
                self._file_mtime = self.config_path.stat().st_mtime
                logger.info(f"Config file {self.config_path} loaded successfully")
        except yaml.YAMLError as e:
            logger.error(f"YAML parse error: {e}")
            self.config_data = {}
        except IOError as e:
            logger.error(f"Error reading config file: {e}")
            self.config_data = {}
    
    def get(self, key_path: str, default: Any = None) -> Any:
        """Get config value by path.

        Supports dot-separated nested access, e.g. 'database.host'

        Args:
            key_path: Config key path using dots for nesting
            default: Default value when key doesn't exist

        Returns:
            Config value, or default if not found

        Examples:
            >>> config = ConfigManager()
            >>> config.get('database.host', 'localhost')
            'localhost'
        """
        if not key_path:
            return default
        
        keys = key_path.split('.')
        value: Any = self.config_data
        
        try:
            for key in keys:
                value = value[key]
            return value
        except (KeyError, TypeError):
            return default
    
    def reload(self) -> bool:
        """Reload config file.

        Checks if the file has changed and reloads if necessary.

        Returns:
            bool: Whether the config was successfully reloaded
        """
        if not self.config_path.exists():
            logger.warning(f"Config file {self.config_path} does not exist, cannot reload")
            return False
        
        try:
            current_mtime = self.config_path.stat().st_mtime
            if self._file_mtime is not None and current_mtime == self._file_mtime:
                logger.debug("Config file unchanged, skipping reload")
                return True
            
            self._load_config()
            return True
        except IOError as e:
            logger.error(f"Error reloading config file: {e}")
            return False
    
    def get_all(self) -> Dict[str, Any]:
        """Get all config data.

        Returns:
            A copy of the full config dictionary
        """
        return self.config_data.copy()
    
    @property
    def config_path_str(self) -> str:
        """Get string representation of the config file path.

        Returns:
            Config file path string
        """
        return str(self.config_path)
