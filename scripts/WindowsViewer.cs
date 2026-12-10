using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

// A native Windows view of the existing CLI pipeline. Extraction stays in the Python service.
internal sealed class DrawingReview : Form
{
    private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
    private readonly Color ink = Color.FromArgb(28, 43, 59);
    private readonly Color accent = Color.FromArgb(230, 64, 67);
    private readonly Label status = new Label();
    private readonly Label fileCount = new Label();
    private readonly Label deviceCount = new Label();
    private readonly Label ioCount = new Label();
    private readonly Label verification = new Label();
    private readonly Label hash = new Label();
    private readonly TextBox log = new TextBox();
    private readonly DataGridView devices = new DataGridView();
    private readonly Button run = new Button();
    private readonly List<Label> stages = new List<Label>();
    private readonly string captureDirectory;
    private readonly bool closeWhenDone;
    private bool busy;

    [STAThread]
    private static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new DrawingReview(args));
    }

    private DrawingReview(string[] args)
    {
        Text = "AutoCAD MCP Server - Drawing Review";
        ClientSize = new Size(1360, 850);
        MinimumSize = Size;
        MaximumSize = Size;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(244, 247, 251);
        Font = new Font("Segoe UI", 11);
        var icon = Path.Combine(root, "Source", "assets", "autocad.ico");
        if (File.Exists(icon)) Icon = new Icon(icon);
        for (int index = 0; index < args.Length; index++)
        {
            if (args[index] == "--capture-dir" && index + 1 < args.Length)
                captureDirectory = Path.GetFullPath(args[++index]);
            if (args[index] == "--close-after-demo") closeWhenDone = true;
        }

        var header = new Panel { Location = new Point(0, 0), Size = new Size(1360, 108), BackColor = ink };
        var logo = Path.Combine(root, "Source", "assets", "branding", "logo.png");
        if (File.Exists(logo))
            header.Controls.Add(new PictureBox { Image = Image.FromFile(logo), SizeMode = PictureBoxSizeMode.Zoom,
                Location = new Point(25, 19), Size = new Size(70, 70) });
        header.Controls.Add(LabelAt("AutoCAD MCP Server", 114, 18, 620, 35, 23, Color.White));
        header.Controls.Add(LabelAt("DRAWING REVIEW  /  LOCAL ENGINEERING DATA", 116, 63, 850, 26, 10, Color.FromArgb(169, 192, 212)));
        header.Controls.Add(LabelAt("STANDALONE MCP  /  WINDOWS", 1010, 42, 315, 26, 10, Color.White));
        Controls.Add(header);

        Controls.Add(LabelAt("Drawing-to-inventory pipeline", 30, 130, 950, 37, 22, ink));
        Controls.Add(LabelAt("Synthetic control project / REV A / DXF + PDF / source-preserving extraction", 33, 175, 1100, 28, 11, Color.DimGray));
        string[] names = { "01   DISCOVER", "02   EXTRACT", "03   INVENTORY", "04   EXPORT" };
        for (int index = 0; index < names.Length; index++)
        {
            var step = LabelAt(names[index], 32 + index * 326, 224, 310, 45, 11, ink);
            step.BackColor = Color.FromArgb(227, 233, 241);
            step.TextAlign = ContentAlignment.MiddleCenter;
            stages.Add(step);
            Controls.Add(step);
        }
        Metric("DRAWINGS", fileCount, 32);
        Metric("DEVICES", deviceCount, 358);
        Metric("PLC I/O", ioCount, 684);
        Metric("EXPORT READBACK", verification, 1010);

        Controls.Add(LabelAt("Device inventory", 33, 390, 800, 30, 15, ink));
        devices.Location = new Point(32, 432);
        devices.Size = new Size(1290, 158);
        devices.BackgroundColor = Color.White;
        devices.BorderStyle = BorderStyle.None;
        devices.ReadOnly = true;
        devices.AllowUserToAddRows = false;
        devices.AllowUserToDeleteRows = false;
        devices.RowHeadersVisible = false;
        devices.AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill;
        devices.EnableHeadersVisualStyles = false;
        devices.ColumnHeadersDefaultCellStyle.BackColor = ink;
        devices.ColumnHeadersDefaultCellStyle.ForeColor = Color.White;
        devices.ColumnHeadersDefaultCellStyle.Font = new Font("Segoe UI", 10, FontStyle.Bold);
        devices.ColumnHeadersHeight = 34;
        devices.RowTemplate.Height = 36;
        devices.DefaultCellStyle.SelectionBackColor = Color.FromArgb(221, 239, 252);
        devices.DefaultCellStyle.SelectionForeColor = ink;
        foreach (string name in new[] { "Tag", "Description", "Manufacturer", "Catalog", "Location", "Object handle" })
            devices.Columns.Add(name, name);
        Controls.Add(devices);

        log.Location = new Point(32, 613);
        log.Size = new Size(1290, 94);
        log.Multiline = true;
        log.ReadOnly = true;
        log.BorderStyle = BorderStyle.FixedSingle;
        log.BackColor = Color.White;
        log.ForeColor = ink;
        log.Font = new Font("Consolas", 10);
        Controls.Add(log);
        hash.Location = new Point(33, 719);
        hash.Size = new Size(1280, 29);
        hash.Font = new Font("Consolas", 9);
        hash.ForeColor = Color.DimGray;
        hash.Text = "Provenance includes drawing hashes, sheet references and source object handles.";
        Controls.Add(hash);

        run.Location = new Point(32, 772);
        run.Size = new Size(240, 46);
        run.Text = "Run sample pipeline";
        run.BackColor = accent;
        run.ForeColor = Color.White;
        run.FlatStyle = FlatStyle.Flat;
        run.FlatAppearance.BorderSize = 0;
        run.Click += async (sender, action) => await RunPipeline();
        Controls.Add(run);
        status.Location = new Point(298, 783);
        status.Size = new Size(1000, 30);
        status.ForeColor = ink;
        status.Text = "Ready. The sample uses repository-authored drawings.";
        Controls.Add(status);
        FormClosing += (sender, action) => { if (busy) { action.Cancel = true; status.Text = "Waiting for the current read to finish."; } };
        Shown += async (sender, action) => { if (Array.IndexOf(args, "--demo") >= 0) await RunPipeline(); };
    }

    private Label LabelAt(string text, int x, int y, int width, int height, int size, Color color)
    {
        return new Label { Text = text, Location = new Point(x, y), Size = new Size(width, height),
            Font = new Font("Segoe UI", size), ForeColor = color };
    }

    private void Metric(string title, Label value, int x)
    {
        var panel = new Panel { Location = new Point(x, 292), Size = new Size(310, 78), BackColor = Color.White };
        panel.Controls.Add(LabelAt(title, 16, 10, 280, 20, 9, Color.DimGray));
        value.Text = "-";
        value.Location = new Point(14, 32);
        value.Size = new Size(280, 40);
        value.Font = new Font("Segoe UI", 22, FontStyle.Bold);
        value.ForeColor = ink;
        panel.Controls.Add(value);
        Controls.Add(panel);
    }

    private async Task<Dictionary<string, object>> Invoke(params string[] arguments)
    {
        var info = new ProcessStartInfo(Path.Combine(root, "Service", "Python", "python.exe"));
        var command = new List<string> { "-I", "-S", "-B", "-X", "utf8", Path.Combine(root, "Service", "StartMcp.py"), "--cli" };
        command.AddRange(arguments);
        info.Arguments = String.Join(" ", command.ConvertAll(value => "\"" + value.Replace("\"", "\\\"") + "\""));
        info.WorkingDirectory = root;
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        using (var process = Process.Start(info))
        {
            var output = process.StandardOutput.ReadToEndAsync();
            var error = process.StandardError.ReadToEndAsync();
            await Task.WhenAll(output, error);
            process.WaitForExit();
            if (process.ExitCode != 0) throw new InvalidOperationException(error.Result);
            return json.Deserialize<Dictionary<string, object>>(output.Result);
        }
    }

    private void SaveFrame(int stage)
    {
        Refresh();
        if (captureDirectory == null) return;
        Directory.CreateDirectory(captureDirectory);
        using (var bitmap = new Bitmap(Width, Height))
        {
            DrawToBitmap(bitmap, new Rectangle(Point.Empty, Size));
            bitmap.Save(Path.Combine(captureDirectory, "stage-" + stage + ".png"));
        }
    }

    private void Step(int stage, string text)
    {
        stages[stage].BackColor = Color.FromArgb(213, 241, 229);
        stages[stage].ForeColor = Color.FromArgb(24, 100, 71);
        log.AppendText(text + Environment.NewLine);
        status.Text = text;
    }

    private async Task RunPipeline()
    {
        busy = true;
        run.Enabled = false;
        devices.Rows.Clear();
        log.Clear();
        fileCount.Text = deviceCount.Text = ioCount.Text = verification.Text = "-";
        verification.ForeColor = ink;
        hash.Text = "Provenance includes drawing hashes, sheet references and source object handles.";
        foreach (var stage in stages)
        {
            stage.BackColor = Color.FromArgb(227, 233, 241);
            stage.ForeColor = ink;
        }
        try
        {
            SaveFrame(0);
            var inventory = await Invoke("inventory", "demo");
            fileCount.Text = ((IList)inventory["items"]).Count.ToString();
            Step(0, "Discovered the configured synthetic drawing inputs.");
            SaveFrame(1);
            await Invoke("inspect", "demo", "control.dxf");
            await Invoke("inspect", "demo", "control.pdf");
            Step(1, "DXF attributes and PDF content extracted with source hashes.");
            SaveFrame(2);
            var project = await Invoke("electrical-build", "demo", "--wdp", "demo.wdp");
            var counts = (Dictionary<string, object>)project["counts"];
            deviceCount.Text = Convert.ToString(counts["devices"]);
            ioCount.Text = Convert.ToString(counts["plc_io"]);
            var records = await Invoke("electrical-show", Convert.ToString(project["project_id"]), "--collection", "devices");
            foreach (Dictionary<string, object> device in (IEnumerable)records["items"])
            {
                var fields = device;
                var source = (Dictionary<string, object>)((IList)device["sources"])[0];
                object handle;
                source.TryGetValue("object_handle", out handle);
                devices.Rows.Add(fields["tag"], fields["description"], fields["manufacturer"], fields["catalog"], fields["location"], handle);
            }
            devices.ClearSelection();
            Step(2, "Inventory assembled. Geometric connections are explicitly interpreted.");
            SaveFrame(3);
            var export = await Invoke("electrical-export", Convert.ToString(project["project_id"]));
            if (!Convert.ToBoolean(export["readback_verified"])) throw new InvalidOperationException("Export readback failed.");
            verification.Text = "VERIFIED";
            verification.ForeColor = Color.FromArgb(24, 130, 83);
            hash.Text = "JSON SHA-256  " + Convert.ToString(export["sha256"]);
            Step(3, "Structured JSON exported and read back successfully. Drawing references retained.");
            run.Enabled = true;
            status.Text = "Pipeline complete. Export readback verified.";
            SaveFrame(4);
        }
        catch (Exception error)
        {
            status.Text = "Pipeline stopped. " + error.Message;
            log.AppendText(error.ToString());
            SaveFrame(9);
            Environment.ExitCode = 1;
        }
        finally
        {
            busy = false;
            run.Enabled = true;
            if (closeWhenDone) Close();
        }
    }
}
