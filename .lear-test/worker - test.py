import docker
import kr8s 

demon  = docker.from_env()

output = demon.containers.run("alpine", "echo hello world")
print(output.decode())  # 'hello world\n'

container = demon.containers.run(
    "nginx:alpine",
    name="web_server6",
    ports={"80/tcp": 8080},
    detach=True
)
#logs = container.logs(tail=10).decode()

# Потоковое чтение (аналог docker logs -f)
# for line in container.logs(stream=True):
#    print(line.decode().strip())

Del_All = input("Delete all containers?: ")

if Del_All:
    for cont in demon.containers.list(all=True, filters={"ancestor":"alpine"}):
        cont.stop()
        cont.remove()

for node in kr8s.get("nodes"):
    print(node.name)