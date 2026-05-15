using Microsoft.AspNetCore.Mvc;
using SmashCam.LocalBackend.Data;
using SmashCam.LocalBackend.Models;
using SmashCam.LocalBackend.Services;
using System.Text.Json;

namespace SmashCam.LocalBackend.Controllers
{
    [ApiController]
    [Route("api/[controller]")]
    public class MatchController : ControllerBase
    {
        private readonly ApplicationDbContext _context;
        private readonly CameraRecordingService _cameraService;
        private readonly ILogger<MatchController> _logger;

        public MatchController(ApplicationDbContext context, CameraRecordingService cameraService, ILogger<MatchController> logger)
        {
            _context = context;
            _cameraService = cameraService;
            _logger = logger;
        }

        [HttpPost("start")]
        public async Task<IActionResult> StartMatch()
        {
            var match = new Match();
            _context.Matches.Add(match);
            await _context.SaveChangesAsync();

            _cameraService.StartRecording(match.Id);

            return Ok(new { Message = "Match started", MatchId = match.Id });
        }

        [HttpPost("end/{id}")]
        public async Task<IActionResult> EndMatch(string id)
        {
            var match = await _context.Matches.FindAsync(id);
            if (match == null) return NotFound();

            if (match.Status != "RECORDING") return BadRequest("Match is not currently recording.");

            match.EndTime = DateTime.UtcNow;
            await _context.SaveChangesAsync();

            await _cameraService.StopRecordingAndUploadAsync(match.Id);

            return Ok(new { Message = "Match ended, processing started." });
        }

        public class WebhookPayload
        {
            public string match_id { get; set; } = "";
            public string status { get; set; } = "";
            public string highlight_url { get; set; } = "";
            public JsonElement stats { get; set; }
        }

        [HttpPost("webhook")]
        public async Task<IActionResult> Webhook([FromBody] WebhookPayload payload)
        {
            _logger.LogInformation($"Received webhook for Match {payload.match_id}. Status: {payload.status}");

            var match = await _context.Matches.FindAsync(payload.match_id);
            if (match == null) return NotFound();

            match.Status = payload.status;
            match.HighlightUrl = payload.highlight_url;
            await _context.SaveChangesAsync();

            _logger.LogInformation($"[WHATSAPP SIMULATION] Match {match.Id} is ready! Watch highlights here: {match.HighlightUrl}");

            return Ok();
        }

        [HttpGet("status/{id}")]
        public async Task<IActionResult> GetStatus(string id)
        {
            var match = await _context.Matches.FindAsync(id);
            if (match == null) return NotFound();
            return Ok(match);
        }
    }
}
