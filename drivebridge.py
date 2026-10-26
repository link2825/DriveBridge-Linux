#!/usr/bin/env python3
"""DriveBridge Linux - GTK3 beta."""
import shutil
import subprocess
import threading
from pathlib import Path
try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GLib
except (ImportError, ValueError) as exc:
    raise SystemExit("Instala GTK3: sudo apt install python3-gi gir1.2-gtk-3.0: " + str(exc))
ROOT = Path(__file__).resolve().parent
class Window(Gtk.Window):
    def __init__(self):
        super().__init__(title="DriveBridge Linux")
        self.set_default_size(760, 530)
        self.set_border_width(18)
        self.connect("destroy", Gtk.main_quit)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(outer)
        title = Gtk.Label()
        title.set_markup("<span size='xx-large' weight='bold'>DriveBridge Linux</span>")
        title.set_xalign(0)
        outer.pack_start(title, False, False, 0)
        outer.pack_start(Gtk.Label(label="Google Drive mediante rclone · Beta privada"), False, False, 0)
        row = Gtk.Box(spacing=8)
        outer.pack_start(row, False, False, 0)
        row.pack_start(Gtk.Label(label="Remoto:"), False, False, 0)
        self.remote = Gtk.ComboBoxText()
        row.pack_start(self.remote, True, True, 0)
        for label, fn in [("Actualizar remotos",self.refresh),("Configurar Google",self.configure),("Instalar montaje",self.install),("Comprobar",self.diagnose),("Desinstalar",self.uninstall)]:
            btn = Gtk.Button(label=label)
            btn.connect("clicked",fn)
            outer.pack_start(btn,False,False,0)
        self.output = Gtk.TextView()
        self.output.set_editable(False)
        self.output.set_monospace(True)
        scroll=Gtk.ScrolledWindow()
        scroll.add(self.output)
        outer.pack_start(scroll,True,True,0)
        self.log("OAuth se configura mediante rclone. Nunca pegues secretos en el registro.")
        self.refresh()
    def log(self,message):
        buf=self.output.get_buffer()
        buf.insert(buf.get_end_iter(),str(message)+"\n")
        return False
    def run(self,argv):
        self.log("Ejecutando: "+argv[0])
        def worker():
            try:
                p=subprocess.run(argv,capture_output=True,text=True,timeout=120,cwd=str(ROOT))
                output=(p.stdout or "")+(p.stderr or "")
                GLib.idle_add(self.log,output[-8000:] or ("Completado" if p.returncode==0 else "Error"))
            except (OSError,subprocess.TimeoutExpired) as exc:
                GLib.idle_add(self.log,str(exc))
        threading.Thread(target=worker,daemon=True).start()
    def refresh(self,*_):
        self.remote.remove_all()
        if not shutil.which("rclone"):
            self.log("Instala rclone y fuse3 antes de continuar.")
            return
        try:
            p=subprocess.run(["rclone","listremotes"],capture_output=True,text=True,timeout=20)
            for name in p.stdout.splitlines():
                if name.endswith(":"):
                    self.remote.append_text(name[:-1])
            if len(self.remote.get_model()):
                self.remote.set_active(0)
            else:
                self.log("No hay remotos; pulsa Configurar Google.")
        except (OSError,subprocess.TimeoutExpired) as exc:
            self.log(str(exc))
    def configure(self,*_):
        terminal=next((x for x in ("gnome-terminal","kgx","x-terminal-emulator") if shutil.which(x)),None)
        if not terminal:
            self.log("Abre una terminal y ejecuta: rclone config")
            return
        cmd=[terminal,"--","rclone","config"] if terminal in ("gnome-terminal","kgx") else [terminal,"-e","rclone","config"]
        try:
            subprocess.Popen(cmd)
            self.log("Al terminar OAuth, pulsa Actualizar remotos.")
        except OSError as exc:
            self.log(str(exc))
    def confirm(self,heading,detail):
        dialog=Gtk.MessageDialog(transient_for=self,flags=0,message_type=Gtk.MessageType.QUESTION,buttons=Gtk.ButtonsType.OK_CANCEL,text=heading)
        dialog.format_secondary_text(detail)
        result=dialog.run()==Gtk.ResponseType.OK
        dialog.destroy()
        return result
    def install(self,*_):
        name=self.remote.get_active_text()
        if not name:
            self.log("Selecciona un remoto primero.")
            return
        if self.confirm("¿Instalar montaje automático?","Creará ~/GoogleDrive y un servicio systemd de usuario."):
            self.run(["bash",str(ROOT/"scripts/install.sh"),name])
    def diagnose(self,*_):
        self.run(["bash",str(ROOT/"scripts/diagnose.sh")])
    def uninstall(self,*_):
        if self.confirm("¿Desactivar montaje?","Cierra documentos y confirma que no queden escrituras pendientes."):
            self.run(["bash",str(ROOT/"scripts/uninstall.sh"),"--yes"])
if __name__=="__main__":
    Window().show_all()
    Gtk.main()
