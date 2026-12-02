#!/usr/bin/env python3
"""
pciefpga 上的 DMA 探测 TCP 服务（替代 MQTT 控制面）
协议（按行，纯文本）：
  PING                          -> PONG
  PROBE <addr_hex>              -> PROBE <addr> rtt=<cycles> data=<hex> wall=<us>
  SCAN <start_hex> <end_hex> <step_hex>
                                -> 逐行 "<addr_hex>,<rtt_hex>" 流式输出，结束 DONE n=.. errs=..
  QUIT                          -> 断开
连续 3 个读错误 -> ABORT channel broken（宿主机需 setpci COMMAND.w=0x0006 恢复）
"""
import os, sys, array, fcntl, time, socket, socketserver

DEV_MEM = '/dev/zc_dma_mem_0'
IOCTL_GPIO1 = 0x8004cc03


class DeviceMem:
    def __init__(self, path=DEV_MEM):
        self.fd = os.open(path, os.O_RDWR)

    def read8(self, addr):
        os.lseek(self.fd, addr, os.SEEK_SET)
        return os.read(self.fd, 8)

    def gpio1(self):
        buff = array.array('I', [0])
        fcntl.ioctl(self.fd, IOCTL_GPIO1, buff, 1)
        return buff[0]

    def close(self):
        os.close(self.fd)


class Handler(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup()
        self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    def handle(self):
        try:
            dev = DeviceMem()
        except OSError as e:
            self.wfile.write(f"FATAL cannot open {DEV_MEM}: {e}\n".encode())
            return
        self.wfile.write(b"READY dma_scan_server 1.0\n")
        try:
            for raw in self.rfile:
                line = raw.decode(errors='replace').strip()
                if not line:
                    continue
                parts = line.split()
                cmd = parts[0].upper()
                try:
                    if cmd == 'PING':
                        self.wfile.write(b"PONG\n")
                    elif cmd == 'PROBE' and len(parts) == 2:
                        addr = int(parts[1], 16)
                        t0 = time.monotonic()
                        data = dev.read8(addr)
                        rtt = dev.gpio1()
                        wall_us = (time.monotonic() - t0) * 1e6
                        self.wfile.write(
                            f"PROBE {addr:x} rtt={rtt} data={data.hex()} wall={wall_us:.0f}us\n".encode())
                    elif cmd == 'SCAN' and len(parts) == 4:
                        start = int(parts[1], 16)
                        end = int(parts[2], 16)
                        step = int(parts[3], 16)
                        if step <= 0 or start > end:
                            self.wfile.write(b"ERR bad range\n")
                            continue
                        n = errs = 0
                        addr = start
                        while addr <= end:
                            try:
                                dev.read8(addr)
                                rtt = dev.gpio1()
                                self.wfile.write(f"{addr:x},{rtt:x}\n".encode())
                                n += 1
                            except OSError as e:
                                errs += 1
                                self.wfile.write(f"ERR {addr:x} {e}\n".encode())
                                if errs >= 3:
                                    self.wfile.write(b"ABORT channel broken (host AER?)\n")
                                    break
                            addr += step
                        self.wfile.write(f"DONE n={n} errs={errs}\n".encode())
                    elif cmd == 'LIST' and len(parts) == 2:
                        n_addr = int(parts[1])
                        addrs = []
                        for _ in range(n_addr):
                            line = self.rfile.readline()
                            if not line:
                                break
                            addrs.append(int(line.strip(), 16))
                        n = errs = 0
                        try:
                            for addr in addrs:
                                try:
                                    dev.read8(addr)
                                    rtt = dev.gpio1()
                                    self.wfile.write(f"{addr:x},{rtt:x}\n".encode())
                                    n += 1
                                except OSError as e:
                                    errs += 1
                                    self.wfile.write(f"ERR {addr:x} {e}\n".encode())
                        except (BrokenPipeError, ConnectionResetError):
                            pass  # 客户端中途断开：本轮已读到一半，安静收尾，不中断驱动事务
                        self.wfile.write(f"DONE n={n} errs={errs}\n".encode())
                    elif cmd == 'QUIT':
                        break
                    else:
                        self.wfile.write(b"ERR bad command\n")
                except ValueError:
                    self.wfile.write(b"ERR bad hex\n")
                except OSError as e:
                    self.wfile.write(f"ERR {e}\n".encode())
                    break
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            try:
                dev.close()
            except Exception:
                pass


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9900

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Server(('0.0.0.0', port), Handler)
    print(f"dma_scan_server listening on {port}", flush=True)
    srv.serve_forever()
