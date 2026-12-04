<footer>
    <hr>
    <p><i class="u-fa-brand fa-duotone fa-solid fa-copyright"></i> Robert Powell 2000 - <?= date('Y') ?></p>
</footer>
</div>


<dialog id="myModal" class="modal" aria-labelledby="myModalTitle">
    <div class="modal-dialog modal-lg">

        <div class="modal-content">
            <div class="modal-header d-block">
                <h3 class="modal-title text-black text-center" id="myModalTitle"><i class="u-fa-warn-brand fad fa-exclamation-triangle fa-2x"></i> Robert Powell</h3>
                <button type="button" class="close" data-dismiss="modal" aria-label="Close"><i class="fal fa-times fa-2x text-white"></i></button>
            </div>
            <div id="modalbody" class="modal-body">
				<p class="font-weight-bold">Update July 2026</p>
                <p>There are no current updates to report.</p>
					</div>
                <div class="text-center">
                    <p>If you need to contact me you can do so using the details below.</p>
                    <h4><i class="u-fa-brand fa-duotone fa-solid fa-phone" ></i><a href="tel:+447970123407"> +44 7970 123 407</a></h4>
                    <div class="d-block d-sm-none">(Tap to dial)</div>
		<h4><i class="u-fa-brand fa-duotone fa-solid fa-envelope"></i> <a href="contact.php">Contact form</a></h4>
                </div>
                <div class="modal-footer bg-light">
                    <button type="button" class="u-btn-brand btn btn-info" data-dismiss="modal">Close</button>
                </div>
            </div>

        </div>


    </div>
</dialog>

<script src="<?= $asset('/scripts/site.js') ?>" defer nonce="<?= htmlspecialchars($csp_nonce) ?>"></script>

</body>

</html>
