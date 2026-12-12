"""Minecraft Manager desktop UI. All widgets are changed on the GUI thread."""
import os, sys
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,Slot
from PySide6.QtGui import QPalette,QColor
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QTabWidget,QVBoxLayout,QHBoxLayout,
    QPushButton,QLabel,QPlainTextEdit,QProgressBar,QLineEdit,QSpinBox,QCheckBox,QTreeWidget,QTreeWidgetItem,
    QMessageBox,QComboBox,QFileDialog,QFormLayout,QScrollArea)
from ..services import config, minecraft, updater, signing, github_api
from ..version import APP_VERSION
from ..services.path_security import safe_rel,is_link
from ..services.threading_worker import run_in_thread


# Visual styling only. All button actions and worker behavior remain unchanged.
# Pastel colors follow the original Minecraft Manager interface.
WINDOW_STYLE = """
QMainWindow, QTabWidget::pane { background: #2b2b2b; }
QWidget { color: #eeeeee; }
QTabWidget::pane { border: 1px solid #3c3c3c; border-radius: 4px; }
QTabBar::tab {
    background: #202020; color: #dddddd; border: 1px solid #383838;
    padding: 7px 16px; margin-right: 2px; border-top-left-radius: 5px;
    border-top-right-radius: 5px;
}
QTabBar::tab:selected { background: #373737; color: #ffffff; }
QTabBar::tab:hover:!selected { background: #303030; }
QTabBar::tab:disabled { color: #777777; }
QLabel { background: transparent; }
QPlainTextEdit, QTreeWidget, QLineEdit, QSpinBox, QComboBox {
    background: #272727; color: #eeeeee; border: 1px solid #414141;
    border-radius: 5px; padding: 5px; selection-background-color: #536b8b;
    selection-color: #ffffff;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTreeWidget:focus { border-color: #7798c2; }
QPlainTextEdit:disabled, QTreeWidget:disabled, QLineEdit:disabled,
QSpinBox:disabled, QComboBox:disabled { color: #888888; }
QTreeWidget::item { min-height: 20px; }
QTreeWidget::item:hover { background: #383838; }
QTreeWidget::item:selected { background: #455c77; }
QTreeWidget::item:disabled { color: #777777; }
QHeaderView::section {
    background: #383838; color: #eeeeee; padding: 5px;
    border: none; border-bottom: 1px solid #484848;
}
QPushButton {
    background: #404040; color: #eeeeee; border: 1px solid #515151;
    border-radius: 6px; padding: 7px 10px; min-height: 20px;
    font-weight: 600;
}
QPushButton:hover { background: #4c4c4c; }
QPushButton:pressed { background: #333333; }
QPushButton[role="update"] { background: #96bd92; color: #172317; border-color: #96bd92; }
QPushButton[role="update"]:hover { background: #acd0a8; }
QPushButton[role="update"]:pressed { background: #7da67a; }
QPushButton[role="cancel"] { background: #b77d7d; color: #201313; border-color: #b77d7d; }
QPushButton[role="cancel"]:hover { background: #ca9191; }
QPushButton[role="cancel"]:pressed { background: #a26767; }
QPushButton[role="build"] { background: #708fbb; color: #101c2c; border-color: #708fbb; }
QPushButton[role="build"]:hover { background: #89a6cf; }
QPushButton[role="build"]:pressed { background: #597ba9; }
QPushButton[role="publish"] { background: #8f80aa; color: #1b1426; border-color: #8f80aa; }
QPushButton[role="publish"]:hover { background: #a79ac0; }
QPushButton[role="publish"]:pressed { background: #796a96; }
QPushButton[role="save"] { background: #80b77e; color: #142314; border-color: #80b77e; }
QPushButton[role="save"]:hover { background: #98ca96; }
QPushButton[role="save"]:pressed { background: #6a9d68; }
QPushButton[role="reset"] { background: #c99a70; color: #291a10; border-color: #c99a70; }
QPushButton[role="reset"]:hover { background: #ddb18b; }
QPushButton[role="reset"]:pressed { background: #b78559; }
QPushButton:focus, QPushButton[role]:focus { border: 1px solid #eeeeee; }
QPushButton:disabled, QPushButton[role]:disabled, QPushButton[role]:disabled:hover, QPushButton[role]:disabled:pressed {
    background: #393939; color: #888888; border: 1px solid #474747;
}
QProgressBar {
    background: #222222; color: #eeeeee; border: 1px solid #404040;
    border-radius: 5px; min-height: 16px; max-height: 16px;
    text-align: center;
}
QProgressBar::chunk { background: #a86d35; border-radius: 4px; }
QCheckBox { spacing: 8px; padding: 3px 0; }
QScrollArea { border: none; background: #2b2b2b; }
QScrollBar:vertical { background: #252525; width: 11px; margin: 0; }
QScrollBar::handle:vertical { background: #555555; min-height: 24px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: #777777; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""

class MainWindow(QMainWindow):
    def __init__(self,silent=False,startup=True):
        super().__init__(); self.setWindowTitle(f'Minecraft Manager {APP_VERSION}'); self.resize(980,720)
        self._apply_theme()
        self.s=config.load_settings(); self.silent=silent; self._thread=None; self._worker=None
        self._result=None; self._error=None; self._kind=''; self._queue=[]; self._last_pack=None; self._build_failed=False
        self.tabs=QTabWidget(); self.tabs.addTab(self._user_tab(),'User'); self.tabs.addTab(self._admin_tab(),'Admin'); self.tabs.addTab(self._settings_tab(),'Settings'); self.setCentralWidget(self.tabs)
        self.tabs.setCurrentIndex(1 if self.s['start_tab']=='admin' else 0)
        self._populate_tree(); self._refresh_local(); self._refresh_backups()
        if startup: QTimer.singleShot(0,self._startup)
    def _apply_theme(self):
        # A dark palette also covers native controls not explicitly styled in QSS.
        palette=QPalette(self.palette())
        colors={QPalette.ColorRole.Window:'#2b2b2b', QPalette.ColorRole.WindowText:'#eeeeee',
                QPalette.ColorRole.Base:'#272727', QPalette.ColorRole.AlternateBase:'#303030',
                QPalette.ColorRole.Text:'#eeeeee', QPalette.ColorRole.Button:'#404040',
                QPalette.ColorRole.ButtonText:'#eeeeee', QPalette.ColorRole.Highlight:'#536b8b',
                QPalette.ColorRole.HighlightedText:'#ffffff', QPalette.ColorRole.ToolTipBase:'#383838',
                QPalette.ColorRole.ToolTipText:'#eeeeee', QPalette.ColorRole.PlaceholderText:'#a0a0a0'}
        for role,color in colors.items(): palette.setColor(role,QColor(color))
        for role in (QPalette.ColorRole.WindowText,QPalette.ColorRole.Text,QPalette.ColorRole.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled,role,QColor('#888888'))
        self.setPalette(palette)
        self.setStyleSheet(WINDOW_STYLE)
    def _button(self,label,slot,role=None):
        b=QPushButton(label)
        if role: b.setProperty('role',role)
        b.clicked.connect(slot)
        return b
    def _row(self,layout,*widgets):
        row=QHBoxLayout(); row.setSpacing(7)
        for w in widgets: row.addWidget(w)
        layout.addLayout(row); return row
    def _page_layout(self,widget):
        layout=QVBoxLayout(widget); layout.setContentsMargins(11,11,11,11); layout.setSpacing(8)
        return layout
    def _user_tab(self):
        w=QWidget(); v=self._page_layout(w)
        self.btnCheck=self._button('Check for updates',self._check)
        self.btnUpdate=self._button('Update to Latest',self._update,'update')
        self.btnForce=self._button('Reinstall latest',self._force)
        self.btnCancel=self._button('Cancel',self._cancel,'cancel'); self.btnCancel.setEnabled(False)
        actions=self._row(v,self.btnCheck,self.btnUpdate,self.btnForce,self.btnCancel)
        for i,stretch in enumerate((1,3,1,1)): actions.setStretch(i,stretch)
        self.lblLocal=QLabel(); self.lblLatest=QLabel('Latest: not checked'); self.lblLatest.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter); self._row(v,self.lblLocal,self.lblLatest)
        self.downloadInfo=QLabel(''); v.addWidget(self.downloadInfo)
        self.progress=QProgressBar(); v.addWidget(self.progress)
        v.addWidget(QLabel('Signed release notes')); self.notes=QPlainTextEdit(); self.notes.setReadOnly(True); self.notes.setMaximumHeight(100); v.addWidget(self.notes)
        v.addWidget(QLabel('Activity')); self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(3000); v.addWidget(self.log,1)
        self.backupList=QComboBox(); self.btnRestore=self._button('Restore selected backup',self._restore,'reset')
        self.btnRefresh=self._button('Refresh backups',self._refresh_backups); self.btnOpen=self._button('Open Backups Folder',self._open_backups)
        backup_row=self._row(v,self.backupList,self.btnRestore,self.btnRefresh,self.btnOpen); backup_row.setStretch(0,1)
        self.backupList.setMinimumWidth(120)
        return w
    def _admin_tab(self):
        w=QWidget(); v=self._page_layout(w)
        self.tree=QTreeWidget(); self.tree.setHeaderLabels(['Include in pack']); v.addWidget(self.tree,2)
        self.btnBuild=self._button('Build Pack',self._build,'build'); self.btnPublish=self._button('Publish to GitHub Release',self._publish,'publish')
        self.btnSaveSel=self._button('Save Selection',self._save_selection,'save'); self.btnResetSel=self._button('Reset Pack',self._reset_selection,'reset')
        self.btnTree=self._button('Refresh files',self._refresh_tree); actions=self._row(v,self.btnBuild,self.btnPublish,self.btnSaveSel,self.btnResetSel,self.btnTree)
        for i,stretch in enumerate((1,2,1,1,1)): actions.setStretch(i,stretch)
        self.changelog=QPlainTextEdit(); self.changelog.setPlaceholderText('Describe this package update (included in the signed manifest and GitHub release notes).'); self.changelog.setMaximumHeight(90); v.addWidget(self.changelog)
        self.adminProgress=QProgressBar(); v.addWidget(self.adminProgress)
        self.adminLog=QPlainTextEdit(); self.adminLog.setReadOnly(True); self.adminLog.setMaximumBlockCount(3000); v.addWidget(self.adminLog,1); return w
    def _settings_tab(self):
        scroll=QScrollArea(); scroll.setWidgetResizable(True); w=QWidget(); w.setAutoFillBackground(True); v=self._page_layout(w); f=QFormLayout(); f.setHorizontalSpacing(12); f.setVerticalSpacing(8); v.addLayout(f)
        self.edOwner=QLineEdit(self.s['repo_owner']); self.edRepo=QLineEdit(self.s['repo_name']); self.edPath=QLineEdit(self.s['minecraft_path']); f.addRow('Owner / Org',self.edOwner); f.addRow('Repository',self.edRepo)
        pathrow=QHBoxLayout(); pathrow.setSpacing(7); pathrow.addWidget(self.edPath); pathrow.addWidget(self._button('Browse',self._browse)); pathrow.addWidget(self._button('Find .minecraft',lambda:self.edPath.setText(config.default_minecraft_path()))); f.addRow('Minecraft Path',pathrow)
        self.startTab=QComboBox(); self.startTab.addItems(['User','Admin']); self.startTab.setCurrentText(self.s['start_tab'].title()); f.addRow('Start screen',self.startTab)
        self.keepSpin=QSpinBox(); self.keepSpin.setRange(1,50); self.keepSpin.setValue(int(self.s['keep_backups'])); f.addRow('Keep backups',self.keepSpin)
        self.flags={}
        for key,label in [('dry_run','Dry run (preview only)'),('auto_update','Automatic update on startup'),('auto_close','Close after successful startup task'),('silent_startup','Silent startup update (requires automatic update and auto close)'),('auto_build','Auto Build Pack on startup (admin)'),('auto_publish','Auto Publish to GitHub on startup (admin)')]:
            cb=QCheckBox(label); cb.setChecked(bool(self.s[key])); self.flags[key]=cb; v.addWidget(cb)
        self.edPAT=QLineEdit(); self.edPAT.setEchoMode(QLineEdit.EchoMode.Password); self.edPAT.setPlaceholderText('GitHub PAT'); self._row(v,self.edPAT,self._button('Save PAT (DPAPI)',self._save_pat,'save'))
        v.addWidget(QLabel('Signing trust (required for updates)'))
        self.edPublic=QLineEdit(self.s.get('trusted_public_key','')); self.edPublic.setPlaceholderText('Administrator public key (Base64)'); self._row(v,self.edPublic,self._button('Copy trusted public key',lambda:QApplication.clipboard().setText(self.edPublic.text())))
        self.keyFingerprint=QLabel(''); self.keyFingerprint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); v.addWidget(self.keyFingerprint); self.edPublic.textChanged.connect(self._fingerprint); self._fingerprint()
        self._row(v,self._button('Generate / show admin signing key',self._generate_key,'build'),self._button('Copy admin public key',self._copy_key))
        self.adminKey=QLineEdit(); self.adminKey.setReadOnly(True); self.adminKey.setPlaceholderText('Public key only — private key never displayed'); v.addWidget(self.adminKey)
        self.status=QLabel(''); self.status.setWordWrap(True); v.addWidget(self._button('Save Settings',self._save_settings,'save')); v.addWidget(self.status); v.addStretch(); scroll.setWidget(w); return scroll
    def _fingerprint(self):
        try: self.keyFingerprint.setText('SHA-256 fingerprint: '+signing.fingerprint(self.edPublic.text().strip()))
        except Exception: self.keyFingerprint.setText('No valid public key entered.')
    def _browse(self):
        p=QFileDialog.getExistingDirectory(self,'Select Minecraft folder',self.edPath.text());
        if p: self.edPath.setText(p)
    def _save_pat(self):
        try: config.set_pat(self.edPAT.text().strip()); self.edPAT.clear(); self.status.setText('PAT encrypted and saved.')
        except Exception as exc: self.status.setText(str(exc))
    def _generate_key(self):
        try:
            key=signing.generate_key(); self.adminKey.setText(key); self.status.setText('Public key ready. Share it with players through a trusted channel. Private key is stored locally using DPAPI.')
        except Exception as exc: self.status.setText(str(exc))
    def _copy_key(self):
        if self.adminKey.text(): QApplication.clipboard().setText(self.adminKey.text()); self.status.setText('Admin public key copied.')
    def _save_settings(self):
        try:
            old=config.load_settings(); s=dict(old); s.update(repo_owner=self.edOwner.text().strip(),repo_name=self.edRepo.text().strip(),minecraft_path=self.edPath.text().strip(),start_tab=self.startTab.currentText().lower(),keep_backups=self.keepSpin.value())
            s.update({k:cb.isChecked() for k,cb in self.flags.items()})
            key=self.edPublic.text().strip(); repo=config.repo_identity(s)
            if not s['repo_owner'] or not s['repo_name'] or not s['minecraft_path']: raise ValueError('Repository and Minecraft path are required.')
            if key: signing.fingerprint(key)
            if key and (key!=old.get('trusted_public_key') or repo!=old.get('trusted_repo')):
                if QMessageBox.question(self,'Trust signing key',f'Trust this key for {repo}?\n\nFingerprint:\n{signing.fingerprint(key)}\n\nCompare this with your administrator using a trusted channel.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes: return
            s.update(trusted_public_key=key,trusted_repo=repo if key else '')
            # Never associate an installed version with a different installation or publisher.
            changed=any(s[k]!=old[k] for k in ('repo_owner','repo_name','minecraft_path','trusted_public_key'))
            if changed:
                if s['minecraft_path']!=old['minecraft_path']:
                    # Resolve any old pending journal before switching directories.
                    if Path(old['minecraft_path']).is_dir(): minecraft.recover_pending(self.log.appendPlainText)
                s.update(last_applied_version='',last_applied_sha256='',last_applied_source=''); self._last_pack=None
            config.save_settings(s); self.s=s; self.status.setText('Settings saved.')
            self._refresh_local(); self.lblLatest.setText('Latest: not checked'); self.notes.clear(); self._populate_tree(); self._refresh_backups()
        except Exception as exc: self.status.setText(str(exc))
    def _populate_tree(self,selection=None):
        self.tree.clear(); root=Path(self.s['minecraft_path']); saved=set(config.get_include_selection() if selection is None else selection)
        if not self.s['minecraft_path'] or not root.is_dir(): return
        def add(parent,path):
            try: children=sorted(path.iterdir(),key=lambda p:(not p.is_dir(),p.name.casefold()))
            except OSError: return
            for p in children:
                rel=p.relative_to(root).as_posix(); item=QTreeWidgetItem(parent,[rel])
                try: safe_rel(rel); blocked=is_link(p)
                except ValueError: blocked=True
                if blocked:
                    item.setDisabled(True); continue
                item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsAutoTristate)
                item.setCheckState(0,Qt.CheckState.Checked if any(rel==a or rel.startswith(a+'/') for a in saved) else Qt.CheckState.Unchecked)
                if p.is_dir(): add(item,p)
        add(self.tree.invisibleRootItem(),root)
    def _selected(self):
        result=[]
        def walk(item):
            for i in range(item.childCount()):
                ch=item.child(i)
                if ch.isDisabled(): continue
                if ch.checkState(0)==Qt.CheckState.Checked: result.append(ch.text(0))
                elif ch.childCount(): walk(ch)
        walk(self.tree.invisibleRootItem()); return result
    def _refresh_tree(self): self._populate_tree(self._selected())
    def _save_selection(self):
        paths=self._selected(); config.set_include_selection(paths); self.adminLog.appendPlainText(f'[SAVED] {len(paths)} paths.')
    def _reset_selection(self):
        if QMessageBox.question(self,'Reset selection','Uncheck all selections?')==QMessageBox.StandardButton.Yes: self._populate_tree([])
    def _out(self): return Path(sys.executable).parent/'out' if getattr(sys,'frozen',False) else Path.cwd()/'out'
    def _refresh_local(self):
        self.s=config.load_settings(); self.lblLocal.setText('Installed: '+(self.s.get('last_applied_version') or '(unknown)'))
    def _refresh_backups(self):
        self.backupList.clear()
        try:
            for b in minecraft.list_backups(): self.backupList.addItem(f"{b['created']} | {b['version']} | {b['kind']}",b['id'])
        except Exception as exc: self.log.appendPlainText(f'[BACKUPS] {exc}')
        self.btnRestore.setEnabled(self.backupList.count()>0 and self._thread is None)
    def _open_backups(self):
        try: os.startfile(minecraft.backups_dir())
        except Exception as exc: self.log.appendPlainText(str(exc))
    def _startup(self):
        self.s=config.load_settings()
        if self.s['auto_update']: self._queue=['update']
        else:
            self._queue=[name for name,flag in [('build','auto_build'),('publish','auto_publish')] if self.s[flag]]
            if not self._queue: self._queue=['check']
        if self.s['auto_close'] and self._queue!=['check']: self._queue.append('close')
        # Recovery precedes all startup actions, including version checks.
        if self.s['minecraft_path'] and Path(self.s['minecraft_path']).is_dir(): self._start('recover',lambda progress,log,cancelled: minecraft.recover_pending(log))
        else: self._next()
    def _next(self):
        if not self._queue:
            if self.silent: self.silent=False; self.show()
            return
        action=self._queue.pop(0)
        if action=='close': QApplication.instance().quit(); return
        {'check':self._check,'update':self._update,'build':self._build,'publish':self._publish}[action]()
    def _fail_now(self,message):
        self._queue.clear(); self.log.appendPlainText('[ERROR] '+str(message)); self.adminLog.appendPlainText('[ERROR] '+str(message))
        if self.silent: self.silent=False; self.show()
    def _start(self,kind,job):
        if self._thread is not None: return
        self._kind=kind; self._result=None; self._error=None
        self._set_busy(True); bar=self.adminProgress if kind in ('build','publish') else self.progress; bar.setValue(0)
        thread,worker=run_in_thread(job); self._thread=thread; self._worker=worker
        worker.message.connect(self._message); worker.progressed.connect(self._progress); worker.finished.connect(self._success); worker.failed.connect(self._failure); thread.finished.connect(self._finished); thread.start()
    @Slot(str)
    def _message(self,m):
        (self.adminLog if self._kind in ('build','publish') else self.log).appendPlainText(m)
        if m.startswith('[DOWNLOAD]'): self.downloadInfo.setText(m[11:])
    @Slot(float)
    def _progress(self,p): (self.adminProgress if self._kind in ('build','publish') else self.progress).setValue(int(p*100))
    @Slot(object)
    def _success(self,result): self._result=result
    @Slot(str)
    def _failure(self,error): self._error=error
    @Slot()
    def _finished(self):
        thread=self._thread; self._thread=None; self._worker=None; thread.deleteLater(); kind=self._kind
        self._set_busy(False)
        if self._error is not None:
            if kind=='build': self._build_failed=True
            self._message('[ERROR] '+self._error); self._queue.clear(); self.downloadInfo.setText('Task failed.')
            if self.silent: self.silent=False; self.show()
            return
        if kind in ('check','update'):
            result=self._result; m=result['manifest']; self.lblLatest.setText('Latest: '+m['version']); self.notes.setPlainText(str(m.get('changelog') or '(No notes)')); self.downloadInfo.setText({'current':'Already up to date (last installed package).','available':'Update available.','updated':'Update complete.','preview':'Dry run complete.'}[result['status']])
        if kind=='build': self._last_pack=self._result[:2]; self._build_failed=False
        if kind=='publish': self.adminLog.appendPlainText('[DONE] Published '+str(self._result))
        self._refresh_local(); self._refresh_backups(); self._next()
    def _set_busy(self,busy):
        for b in (self.btnCheck,self.btnUpdate,self.btnForce,self.btnRestore,self.btnRefresh,self.btnOpen,self.btnBuild,self.btnPublish,self.btnSaveSel,self.btnResetSel,self.btnTree,self.backupList,self.tree,self.changelog): b.setEnabled(not busy)
        self.tabs.setTabEnabled(2,not busy); self.btnCancel.setEnabled(busy and self._kind in ('update','restore','build'))
        if not busy: self.btnRestore.setEnabled(self.backupList.count()>0)
    def _cancel(self):
        if self._worker: self._worker.cancel(); self.btnCancel.setEnabled(False)
    def _check(self):
        def job(progress,log,cancelled):
            _,m,same=updater.check_latest(); progress(1); return dict(manifest=m,status='current' if same else 'available')
        self._start('check',job)
    def _update(self): self._start('update',updater.update_latest)
    def _force(self):
        if QMessageBox.question(self,'Reinstall','Reinstall the latest signed package and replace its selected paths?')==QMessageBox.StandardButton.Yes:
            self._start('update',lambda progress,log,cancelled:updater.update_latest(progress,log,cancelled,force=True))
    def _restore(self):
        bid=self.backupList.currentData()
        if bid and QMessageBox.question(self,'Restore backup','Restore the paths saved in this backup? Files may be replaced or removed. A new backup will preserve the current state. Restoring an older backup may leave other paths unchanged.')==QMessageBox.StandardButton.Yes:
            self._start('restore',lambda progress,log,cancelled:minecraft.restore_backup(bid,log,cancelled,progress))
    def _build(self):
        paths=self._selected(); notes=self.changelog.toPlainText(); out=self._out()
        if not paths: self._fail_now('Nothing selected.'); return
        self._last_pack=None
        self._start('build',lambda progress,log,cancelled:minecraft.build_pack(paths,out,log,progress,notes,cancelled))
    def _publish(self):
        if self._build_failed: self._fail_now('Previous build failed. Build successfully before publishing.'); return
        z,m=self._last_pack or (str(self._out()/'minecraft-pack.zip'),str(self._out()/'manifest.json'))
        if not Path(z).is_file() or not Path(m).is_file(): self._fail_now('Build a pack first.'); return
        def job(progress,log,cancelled):
            signing.sign_file(m); log('[SIGN] Manifest signed with administrator key.')
            return github_api.publish_pack(m,z,log=log,progress=progress)
        self._start('publish',job)
    def closeEvent(self,event):
        if self._thread is not None:
            self._message('[INFO] A task is running. Cancel it or wait for a safe finish before closing.'); event.ignore()
        else: event.accept()
