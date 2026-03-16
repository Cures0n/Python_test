#!/usr/bin/env python3
"""
Скрипт для парсинга метаданных, скачивания файлов из корпоративного облака,
разархивации и загрузки в Nexus с поддержкой различных типов репозиториев.
"""

import json
import os
import zipfile
import tarfile
import shutil
import tempfile
import requests
from pathlib import Path
from typing import Dict, Any, Optional


class NexusUploader:
    """Класс для загрузки артефактов в Nexus Repository Manager."""
    
    def __init__(self, nexus_url: str, nexus_username: str, nexus_password: str):
        self.nexus_url = nexus_url.rstrip('/')
        self.auth = (nexus_username, nexus_password)
        self.verify_ssl = False  # Для самоподписанных сертификатов
    
    def upload_maven(self, repository: str, group: str, name: str, 
                     version: str, file_path: str, extension: str = 'jar') -> bool:
        """
        Загрузка Maven артефакта.
        
        Args:
            repository: Имя репозитория в Nexus
            group: Group ID (например, com.example)
            name: Artifact ID
            version: Версия артефакта
            file_path: Путь к файлу для загрузки
            extension: Расширение файла (jar, war, pom и т.д.)
        """
        # Преобразуем group ID в путь (com.example -> com/example)
        group_path = group.replace('.', '/')
        
        # Формируем URL для загрузки Maven артефакта
        artifact_name = f"{name}-{version}.{extension}"
        upload_url = f"{self.nexus_url}/repository/{repository}/{group_path}/{name}/{version}/{artifact_name}"
        
        try:
            with open(file_path, 'rb') as f:
                response = requests.put(
                    upload_url,
                    data=f,
                    auth=self.auth,
                    verify=self.verify_ssl
                )
            
            if response.status_code in [200, 201, 204]:
                print(f"✓ Maven артефакт успешно загружен: {upload_url}")
                return True
            else:
                print(f"✗ Ошибка загрузки Maven: {response.status_code} - {response.text}")
                return False
        except Exception as e:
            print(f"✗ Исключение при загрузке Maven: {e}")
            return False
    
    def upload_npm(self, repository: str, file_path: str) -> bool:
        """
        Загрузка NPM пакета.
        
        Args:
            repository: Имя репозитория в Nexus
            file_path: Путь к .tgz файлу NPM пакета
        """
        upload_url = f"{self.nexus_url}/repository/{repository}/"
        
        try:
            with open(file_path, 'rb') as f:
                headers = {'Content-Type': 'application/octet-stream'}
                response = requests.put(
                    upload_url,
                    data=f,
                    auth=self.auth,
                    headers=headers,
                    verify=self.verify_ssl
                )
            
            if response.status_code in [200, 201, 204]:
                print(f"✓ NPM пакет успешно загружен: {upload_url}")
                return True
            else:
                print(f"✗ Ошибка загрузки NPM: {response.status_code} - {response.text}")
                return False
        except Exception as e:
            print(f"✗ Исключение при загрузке NPM: {e}")
            return False
    
    def upload_docker(self, repository: str, image_name: str, tag: str,
                      layers_paths: list) -> bool:
        """
        Загрузка Docker образа.
        
        Args:
            repository: Имя репозитория в Nexus
            image_name: Имя Docker образа
            tag: Тег образа
            layers_paths: Список путей к слоям (manifest.json, layer.tar и т.д.)
        """
        # Для Docker используется специальный API
        upload_url = f"{self.nexus_url}/v2/{repository}/{image_name}/manifests/{tag}"
        
        try:
            # Находим manifest.json среди слоев
            manifest_path = None
            for path in layers_paths:
                if 'manifest.json' in str(path):
                    manifest_path = path
                    break
            
            if not manifest_path:
                print("✗ Не найден manifest.json для Docker образа")
                return False
            
            with open(manifest_path, 'rb') as f:
                manifest_data = json.load(f)
            
            headers = {'Content-Type': 'application/vnd.docker.distribution.manifest.v2+json'}
            response = requests.put(
                upload_url,
                json=manifest_data,
                auth=self.auth,
                headers=headers,
                verify=self.verify_ssl
            )
            
            if response.status_code in [200, 201, 204]:
                print(f"✓ Docker образ успешно загружен: {image_name}:{tag}")
                return True
            else:
                print(f"✗ Ошибка загрузки Docker: {response.status_code} - {response.text}")
                return False
        except Exception as e:
            print(f"✗ Исключение при загрузке Docker: {e}")
            return False
    
    def upload_generic(self, repository: str, file_path: str, 
                       asset_path: str) -> bool:
        """
        Загрузка файла в generic репозиторий.
        
        Args:
            repository: Имя репозитория в Nexus
            file_path: Путь к файлу
            asset_path: Путь внутри репозитория
        """
        upload_url = f"{self.nexus_url}/repository/{repository}/{asset_path}"
        
        try:
            with open(file_path, 'rb') as f:
                response = requests.put(
                    upload_url,
                    data=f,
                    auth=self.auth,
                    verify=self.verify_ssl
                )
            
            if response.status_code in [200, 201, 204]:
                print(f"✓ Файл успешно загружен: {upload_url}")
                return True
            else:
                print(f"✗ Ошибка загрузки: {response.status_code} - {response.text}")
                return False
        except Exception as e:
            print(f"✗ Исключение при загрузке: {e}")
            return False


class CloudStorageClient:
    """Клиент для работы с корпоративным облачным хранилищем."""
    
    def __init__(self, url: str, username: str, password: str):
        self.url = url.rstrip('/')
        self.auth_url = f'{self.url}/auth'
        self.flash_url = f'{self.url}/flash'
        self.username = username
        self.password = password
        self.access_token = None
        self.session = requests.Session()
        self.session.verify = False
    
    def authenticate(self) -> bool:
        """Аутентификация в облачном хранилище."""
        payload = {
            "login": self.username,
            "password": self.password
        }
        
        try:
            response = self.session.post(
                self.auth_url,
                json=payload,
                headers={'Content-Type': 'application/json'}
            )
            print(f"Auth response: {response.status_code}")
            
            if response.text:
                response_json = response.json()
                print(f"Auth JSON: {response_json}")
                self.access_token = response_json['token']['access_token']
                self.session.headers.update({'Authorization': f'Bearer {self.access_token}'})
                print(f"Access token получен: {self.access_token[:20]}...")
                return True
            return False
        except Exception as e:
            print(f"Ошибка аутентификации: {e}")
            return False
    
    def list_flash_drives(self) -> list:
        """Получение списка накопителей."""
        try:
            response = self.session.get(
                f'{self.flash_url}/list',
                headers={'Content-Type': 'application/json'}
            )
            print(f"List flash drives: {response.status_code}")
            response_json = response.json()
            print(f"Flash drives: {response_json}")
            return response_json
        except Exception as e:
            print(f"Ошибка получения списка накопителей: {e}")
            return []
    
    def get_flash_content(self, flash_id: str) -> dict:
        """Получение содержимого накопителя."""
        try:
            response = self.session.get(
                f'{self.flash_url}/{flash_id}',
                headers={'Content-Type': 'application/json'}
            )
            print(f"Get flash content ({flash_id}): {response.status_code}")
            response_json = response.json()
            print(f"Flash content: {response_json}")
            return response_json
        except Exception as e:
            print(f"Ошибка получения содержимого накопителя: {e}")
            return {}
    
    def download_file(self, file_id: str) -> Optional[bytes]:
        """
        Скачивание файла по ID.
        
        Args:
            file_id: ID файла в облачном хранилище
            
        Returns:
            Байты файла или None в случае ошибки
        """
        try:
            # Подготовка к скачиванию
            payload = {"file": file_id, "type": "archive"}
            prepare_resp = self.session.post(
                f'{self.url}/download/prepare',
                json=payload,
                headers={'Content-Type': 'application/json'}
            )
            print(f"Prepare download: {prepare_resp.status_code}")
            prepare_resp_json = prepare_resp.json()
            print(f"Prepare response: {prepare_resp_json}")
            
            if "uuid" in prepare_resp_json:
                download_token = prepare_resp_json["uuid"]
                
                # Скачивание файла
                download_resp = self.session.get(
                    f'{self.url}/download/{download_token}',
                    headers={'Content-Type': 'application/json'}
                )
                print(f"Download response: {download_resp.status_code}")
                
                if download_resp.status_code == 200:
                    return download_resp.content
                else:
                    print(f"Ошибка скачивания: {download_resp.text}")
                    return None
            else:
                print("UUID не получен в ответе на подготовку скачивания")
                return None
        except Exception as e:
            print(f"Ошибка при скачивании файла: {e}")
            return None
    
    def delete_files(self, file_ids: list) -> bool:
        """
        Удаление файлов из облачного хранилища.
        
        Args:
            file_ids: Список ID файлов для удаления
            
        Returns:
            True если успешно, False иначе
        """
        try:
            payload = {"items": file_ids}
            response = self.session.post(
                f'{self.url}/action/delete',
                json=payload,
                headers={'Content-Type': 'application/json'}
            )
            print(f"Delete response: {response.status_code}")
            return response.status_code in [200, 204]
        except Exception as e:
            print(f"Ошибка удаления файлов: {e}")
            return False


class ArchiveExtractor:
    """Класс для работы с архивами."""
    
    @staticmethod
    def extract(archive_bytes: bytes, archive_name: str, extract_to: str) -> list:
        """
        Извлечение содержимого архива.
        
        Args:
            archive_bytes: Байты архива
            archive_name: Имя файла архива (для определения типа)
            extract_to: Директория для извлечения
            
        Returns:
            Список извлеченных файлов
        """
        extracted_files = []
        
        # Создаем временный файл для архива
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(archive_name).suffix) as tmp:
            tmp.write(archive_bytes)
            tmp_path = tmp.name
        
        try:
            # Определяем тип архива по расширению
            if archive_name.endswith('.zip'):
                with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
                    zip_ref.extractall(extract_to)
                    extracted_files = zip_ref.namelist()
            elif archive_name.endswith(('.tar.gz', '.tgz')):
                with tarfile.open(tmp_path, 'r:gz') as tar_ref:
                    tar_ref.extractall(extract_to)
                    extracted_files = tar_ref.getnames()
            elif archive_name.endswith('.tar'):
                with tarfile.open(tmp_path, 'r') as tar_ref:
                    tar_ref.extractall(extract_to)
                    extracted_files = tar_ref.getnames()
            elif archive_name.endswith('.tar.bz2'):
                with tarfile.open(tmp_path, 'r:bz2') as tar_ref:
                    tar_ref.extractall(extract_to)
                    extracted_files = tar_ref.getnames()
            else:
                # Пытаемся определить тип автоматически
                if zipfile.is_zipfile(tmp_path):
                    with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
                        zip_ref.extractall(extract_to)
                        extracted_files = zip_ref.namelist()
                else:
                    print(f"Неизвестный формат архива: {archive_name}")
                    return []
            
            print(f"✓ Архив распакован: {len(extracted_files)} файлов")
            return extracted_files
            
        except Exception as e:
            print(f"✗ Ошибка при распаковке архива: {e}")
            return []
        finally:
            # Удаляем временный файл
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)


class MetadataProcessor:
    """Класс для обработки метаданных файлов."""
    
    def __init__(self, metadata: Dict[str, Any]):
        self.metadata = metadata
    
    def parse(self) -> list:
        """
        Парсинг метаданных.
        
        Returns:
            Список словарей с информацией о файлах
        """
        files_info = []
        
        for filename, info in self.metadata.items():
            file_info = {
                'filename': filename,
                'repository': info.get('repository', ''),
                'group': info.get('group', ''),
                'name': info.get('name', ''),
                'version': info.get('version', ''),
                'format': info.get('format', ''),
                'file_id': info.get('file_id', '')
            }
            files_info.append(file_info)
        
        return files_info


def process_files(metadata: Dict[str, Any], 
                  cloud_url: str,
                  cloud_username: str,
                  cloud_password: str,
                  nexus_url: str,
                  nexus_username: str,
                  nexus_password: str,
                  temp_dir: Optional[str] = None) -> Dict[str, bool]:
    """
    Основной процесс обработки файлов.
    
    Args:
        metadata: Метаданные файлов
        cloud_url: URL облачного хранилища
        cloud_username: Логин облачного хранилища
        cloud_password: Пароль облачного хранилища
        nexus_url: URL Nexus Repository Manager
        nexus_username: Логин Nexus
        nexus_password: Пароль Nexus
        temp_dir: Временная директория для работы
        
    Returns:
        Словарь с результатами обработки (filename -> success)
    """
    results = {}
    
    # Инициализация клиентов
    cloud_client = CloudStorageClient(cloud_url, cloud_username, cloud_password)
    nexus_uploader = NexusUploader(nexus_url, nexus_username, nexus_password)
    
    # Аутентификация в облачном хранилище
    if not cloud_client.authenticate():
        print("✗ Не удалось аутентифицироваться в облачном хранилище")
        return results
    
    # Парсинг метаданных
    processor = MetadataProcessor(metadata)
    files_info = processor.parse()
    
    print(f"\nНайдено файлов для обработки: {len(files_info)}")
    
    # Создаем временную директорию
    if temp_dir:
        work_dir = Path(temp_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        work_dir = Path(tempfile.mkdtemp())
    
    try:
        for file_info in files_info:
            filename = file_info['filename']
            file_id = file_info['file_id']
            repository = file_info['repository']
            format_type = file_info['format']
            group = file_info['group']
            name = file_info['name']
            version = file_info['version']
            
            print(f"\n{'='*60}")
            print(f"Обработка файла: {filename}")
            print(f"  File ID: {file_id}")
            print(f"  Repository: {repository}")
            print(f"  Format: {format_type}")
            print(f"  Group: {group}")
            print(f"  Name: {name}")
            print(f"  Version: {version}")
            print(f"{'='*60}")
            
            # Скачивание файла
            print("\n[1/4] Скачивание файла из облачного хранилища...")
            archive_bytes = cloud_client.download_file(file_id)
            
            if not archive_bytes:
                print(f"✗ Не удалось скачать файл {filename}")
                results[filename] = False
                continue
            
            print(f"✓ Файл скачан: {len(archive_bytes)} байт")
            
            # Распаковка архива
            print("\n[2/4] Распаковка архива...")
            extract_dir = work_dir / filename.replace('.zip', '').replace('.tar.gz', '').replace('.tgz', '')
            extract_dir.mkdir(parents=True, exist_ok=True)
            
            extractor = ArchiveExtractor()
            extracted_files = extractor.extract(archive_bytes, filename, str(extract_dir))
            
            if not extracted_files:
                print(f"✗ Не удалось распаковать архив {filename}")
                results[filename] = False
                continue
            
            # Загрузка в Nexus в зависимости от формата
            print(f"\n[3/4] Загрузка в Nexus (format={format_type})...")
            upload_success = False
            
            if format_type == 'maven':
                # Поиск JAR/WAR/POM файлов в распакованном содержимом
                for extracted_file in extracted_files:
                    file_path = extract_dir / extracted_file
                    if file_path.exists() and file_path.is_file():
                        ext = file_path.suffix.lstrip('.')
                        if ext in ['jar', 'war', 'pom', 'ear']:
                            if nexus_uploader.upload_maven(
                                repository=repository,
                                group=group,
                                name=name,
                                version=version,
                                file_path=str(file_path),
                                extension=ext
                            ):
                                upload_success = True
                                break
                
                # Если не нашли конкретный файл, пробуем загрузить первый подходящий
                if not upload_success:
                    for extracted_file in extracted_files:
                        file_path = extract_dir / extracted_file
                        if file_path.exists() and file_path.is_file():
                            ext = file_path.suffix.lstrip('.')
                            if nexus_uploader.upload_maven(
                                repository=repository,
                                group=group,
                                name=name,
                                version=version,
                                file_path=str(file_path),
                                extension=ext if ext else 'jar'
                            ):
                                upload_success = True
                                break
            
            elif format_type == 'npm':
                # Поиск .tgz файла NPM пакета
                for extracted_file in extracted_files:
                    file_path = extract_dir / extracted_file
                    if file_path.exists() and file_path.is_file():
                        if str(file_path).endswith('.tgz') or str(file_path).endswith('.tar.gz'):
                            if nexus_uploader.upload_npm(repository, str(file_path)):
                                upload_success = True
                                break
                
                # Если не нашли .tgz, пробуем загрузить как есть
                if not upload_success:
                    for extracted_file in extracted_files:
                        file_path = extract_dir / extracted_file
                        if file_path.exists() and file_path.is_file():
                            if nexus_uploader.upload_npm(repository, str(file_path)):
                                upload_success = True
                                break
            
            elif format_type == 'docker':
                # Сборка путей ко всем файлам для Docker образа
                layers_paths = []
                for extracted_file in extracted_files:
                    file_path = extract_dir / extracted_file
                    if file_path.exists() and file_path.is_file():
                        layers_paths.append(str(file_path))
                
                # Используем имя и версию как image_name:tag
                image_name = name if name else filename.split(':')[0]
                tag = version if version else 'latest'
                
                if nexus_uploader.upload_docker(repository, image_name, tag, layers_paths):
                    upload_success = True
            
            else:
                # Generic загрузка для неизвестных форматов
                for extracted_file in extracted_files:
                    file_path = extract_dir / extracted_file
                    if file_path.exists() and file_path.is_file():
                        asset_path = f"{group.replace('.', '/')}/{name}/{version}/{extracted_file}"
                        if nexus_uploader.upload_generic(repository, str(file_path), asset_path):
                            upload_success = True
                            break
            
            results[filename] = upload_success
            print(f"\n[4/4] Результат: {'✓ Успешно' if upload_success else '✗ Ошибка'}")
    
    finally:
        # Очистка временной директории
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
            print(f"\nВременная директория очищена: {work_dir}")
    
    return results


# Пример использования
if __name__ == '__main__':
    # Метаданные файлов
    files_done_download = {
        "work-1.0.0.zip": {
            "repository": "dos-maven-test",
            "group": "cbx",
            "name": "work",
            "version": "1.0.0",
            "format": "maven",
            "file_id": "7dc5ad47-b24c-4a18-b094-a56bbba09536"
        }
    }
    
    # Конфигурация
    CLOUD_URL = "https://your-cloud-storage.com"
    CLOUD_USERNAME = "%mflash_username%"
    CLOUD_PASSWORD = "%mflash_password%"
    
    NEXUS_URL = "https://your-nexus.com"
    NEXUS_USERNAME = "admin"
    NEXUS_PASSWORD = "admin123"
    
    # Обработка файлов
    results = process_files(
        metadata=files_done_download,
        cloud_url=CLOUD_URL,
        cloud_username=CLOUD_USERNAME,
        cloud_password=CLOUD_PASSWORD,
        nexus_url=NEXUS_URL,
        nexus_username=NEXUS_USERNAME,
        nexus_password=NEXUS_PASSWORD
    )
    
    # Вывод результатов
    print("\n" + "="*60)
    print("ИТОГОВЫЕ РЕЗУЛЬТАТЫ:")
    print("="*60)
    for filename, success in results.items():
        status = "✓ УСПЕШНО" if success else "✗ ОШИБКА"
        print(f"{filename}: {status}")
    
    # Подсчет статистики
    total = len(results)
    successful = sum(1 for v in results.values() if v)
    print(f"\nВсего: {total}, Успешно: {successful}, Ошибок: {total - successful}")
