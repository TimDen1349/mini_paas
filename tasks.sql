INSERT INTO tasks (tenant_id, type, payload) VALUES
('minikube', 'deploy', '{"image": "nginx:latest", "replicas": 2, "name": "nginx-a"}'),
('minikube', 'deploy', '{"image": "httpd:latest", "replicas": 1, "name": "httpd-a"}'),
('minikube', 'scale',  '{"name": "nginx-a", "replicas": 3}'),
('minikube', 'delete', '{"name": "httpd-a"}');